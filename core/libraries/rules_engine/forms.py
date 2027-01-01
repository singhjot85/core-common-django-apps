"""
Django maintenance form for ``RuleEngineRulesAdmin``.

Enforces snapshot byte caps, draft-only mutability, and optimistic-concurrency
revision token checks before saving through Django Admin.
"""

from __future__ import annotations

from typing import Any

from django import forms
from django.core.exceptions import ValidationError

from core.libraries.rules_engine.exceptions import RulePayloadLimitError
from core.libraries.rules_engine.model_access import get_rule_model
from core.libraries.rules_engine.models_abstract import (
    IMMUTABLE_CONTENT_FIELDS,
    RuleStatus,
)
from core.libraries.rules_engine.runtime import (
    build_revision_token,
    check_json_byte_size,
    get_rules_engine_settings,
)


class RuleEngineRulesAdminForm(forms.ModelForm):
    """
    Admin form guarding rule edits with revision tokens and snapshot bounds.
    """

    revision_token = forms.CharField(
        required=False,
        widget=forms.HiddenInput(),
    )

    class Meta:
        model = get_rule_model()
        fields = (
            "name",
            "version",
            "description",
            "status",
            "input_schema",
            "output_schema",
            "rule",
            "context",
        )

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """
        Seed the hidden ``revision_token`` when editing an existing rule row.
        """
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            self.fields["revision_token"].initial = build_revision_token(self.instance)

    def clean(self) -> dict[str, Any]:
        """
        Validate revision freshness, immutability rules, and snapshot byte size.

        Returns:
            dict[str, Any]: Validated form data.

        Raises:
            ValidationError: Token is stale, immutable fields changed on a
                non-draft row, or snapshot exceeds ``MAX_SNAPSHOT_BYTES``.
        """
        cleaned = super().clean()
        if self.instance and self.instance.pk:
            self._check_existing_instance(cleaned)
        self._check_snapshot_limits(cleaned)
        return cleaned

    def _check_existing_instance(self, cleaned: dict[str, Any]) -> None:
        """
        Reject stale concurrent submissions and edits to non-draft rows.
        """
        persisted = self.instance.__class__._default_manager.filter(
            pk=self.instance.pk
        ).first()
        if persisted is None:
            return
        submitted = (cleaned.get("revision_token") or "").strip()
        actual = build_revision_token(persisted)
        if not submitted or submitted != actual:
            raise ValidationError(
                "This rule version was modified by another user or is missing a revision token. Reload and try again."
            )
        if persisted.status != RuleStatus.DRAFT:
            changed = [
                name
                for name in IMMUTABLE_CONTENT_FIELDS
                if name in cleaned and cleaned[name] != getattr(persisted, name)
            ]
            if changed:
                raise ValidationError(
                    f"Cannot modify immutable field(s) on '{persisted.status}' rule: {', '.join(changed)}."
                )

    def _check_snapshot_limits(self, cleaned: dict[str, Any]) -> None:
        """
        Enforce ``MAX_SNAPSHOT_BYTES`` across the rule's executable JSON fields.
        """
        snapshot = {
            "input_schema": cleaned.get("input_schema") or {},
            "output_schema": cleaned.get("output_schema") or {},
            "rule": cleaned.get("rule") or {},
            "context": cleaned.get("context") or {},
        }
        max_bytes = get_rules_engine_settings().MAX_SNAPSHOT_BYTES
        try:
            check_json_byte_size(snapshot, max_bytes=max_bytes, label="Rule snapshot")
        except RulePayloadLimitError as exc:
            raise ValidationError(exc.message) from exc
