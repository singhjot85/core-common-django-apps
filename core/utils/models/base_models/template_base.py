import typing

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.db import connection, models
from django.template import Context, Template
from django.utils.translation import gettext_lazy as _

from core.utils.jinja2.environment import environment_for_model
from core.utils.models.base_models.version_base import BaseSemanticVersionModel


class DefaultTemplateTypeChoices(models.TextChoices):
    """Default template type choices."""

    BASE_TEMPLATE = "base_template", _("Base Template")


cache_miss = object()


class ModelFieldCachingMixin(models.Model):
    """Cache selected concrete model fields using schema-scoped lookup keys."""

    CACHE_STRATEGY_COMPILED = 1
    CACHE_STRATEGY_PER_FIELD = 2

    CACHE_LOOKUP_FIELDS = ("id",)
    CACHABLE_FIELDS = None
    CACHING_STRATEGY = CACHE_STRATEGY_COMPILED

    class Meta:
        abstract = True

    @classmethod
    def _validate_cache_config(cls) -> None:
        """
        Reject missing fields and unsupported cache strategies.

        Raises:
            ImproperlyConfigured: for invalid cache configuration.
        """
        if cls.CACHING_STRATEGY not in (
            cls.CACHE_STRATEGY_COMPILED,
            cls.CACHE_STRATEGY_PER_FIELD,
        ):
            raise ImproperlyConfigured(f"Invalid cache strategy for {cls._meta.label}")

        if not cls.CACHE_LOOKUP_FIELDS or not cls.CACHABLE_FIELDS:
            raise ImproperlyConfigured(
                f"Cache fields are not configured for {cls._meta.label}"
            )

        for name in (*cls.CACHE_LOOKUP_FIELDS, *cls.CACHABLE_FIELDS):
            field = cls._meta.get_field(name)
            if not field.concrete or field.is_relation:
                raise ImproperlyConfigured(
                    f"{cls._meta.label}.{name} is not a concrete scalar field"
                )

    @property
    def cache_key(self) -> str:
        """
        Return the model lookup key for this instance.
        """
        return self.get_cache_key(
            *(getattr(self, field) for field in self.CACHE_LOOKUP_FIELDS)
        )

    @classmethod
    def get_cache_key(cls, *lookup_values, field_name: str | None = None) -> str:
        """
        Build a schema-scoped key for one lookup and optional field.

        Args:
            *lookup_values: Values to lookup for in cache.
            field_name (str):

        Returns:
            cache key string

        Raises:
            ValueError
        """
        if len(lookup_values) != len(cls.CACHE_LOOKUP_FIELDS):
            raise ValueError("Cache key values must match CACHE_LOOKUP_FIELDS")

        if field_name is not None and field_name not in cls.CACHABLE_FIELDS:
            raise ValueError(f"{field_name} is not cachable")

        values = ":".join(
            f"{len(text)}:{text}" for text in (str(value) for value in lookup_values)
        )
        key = f"{connection.schema_name}:{cls._meta.app_label}:{cls._meta.model_name}:{values}"
        return f"{key}:field:{field_name}" if field_name is not None else key

    @classmethod
    def _resolve_cache_key(cls, field_name: str, obj: models.Model) -> str:
        """
        Resolve the cache key based on cache stratergy.

        Args:
            field_name (str): Field name for cache key
            obj (Model): Instance for caching and retieval

        Returns:
            resolved cache string
        """
        lookup_values = tuple(getattr(obj, name) for name in cls.CACHE_LOOKUP_FIELDS)
        base_key = cls.get_cache_key(*lookup_values)
        cache_key = f"{base_key}:fields"
        if cls.CACHING_STRATEGY == cls.CACHE_STRATEGY_PER_FIELD:
            cache_key = cls.get_cache_key(*lookup_values, field_name=field_name)

        return cache_key

    @classmethod
    def serialize_for_cache(cls, obj: models.Model) -> dict:
        """
        Serialize template content fields for fast caching in Redis.

        Args:
            obj: BaseTemplateModel instance or None.

        Returns:
            Dictionary with 'plain_content' and 'html_content'.
        """
        data = {}
        for field in cls.CACHABLE_FIELDS:
            data.update({field: cls._get_field_value(field, obj)})

        return data

    def invalidate_cached_fields(self) -> None:
        """
        Delete entries for this instance after its fields change.
        """
        self._validate_cache_config()

        lookup_values = tuple(getattr(self, name) for name in self.CACHE_LOOKUP_FIELDS)
        base_key = self.get_cache_key(*lookup_values)
        cache.delete(base_key)

        if self.CACHING_STRATEGY == self.CACHE_STRATEGY_COMPILED:
            cache.delete(f"{base_key}:fields")

        else:
            cache.delete_many(
                [
                    self.get_cache_key(*lookup_values, field_name=name)
                    for name in self.CACHABLE_FIELDS
                ]
            )

    @classmethod
    def _get_field_value(cls, field_name, obj):
        """
        Read a validated concrete field from a model instance.
        """
        if hasattr(cls, f"_get_{field_name}_for_cache"):
            return getattr(cls, f"_get_{field_name}_for_cache")(field_name, obj)

        return getattr(obj, field_name)

    @classmethod
    def get_cached_value(cls, field_name: str, obj: models.Model) -> typing.Any:
        """
        Return a cached field, populating it from the supplied instance on miss.

        Args:
            field_name (str): Field name for caching
            obj (Model): Instance for field lookup
        """
        cls._validate_cache_config()
        if field_name not in cls.CACHABLE_FIELDS:
            raise ValueError(f"{field_name} is not cachable")

        if not isinstance(obj, cls):
            raise TypeError(f"Expected an instance of {cls._meta.label}")

        cache_key = cls._resolve_cache_key(field_name, obj)
        data = cache.get(cache_key, cache_miss)
        if data is cache_miss:
            data = cls.serialize_for_cache(obj)
            cache.set(cache_key, data, timeout=settings.CACHE_SMALL_TIMEOUT)

        return data[field_name]


class BaseTemplateModel(BaseSemanticVersionModel, ModelFieldCachingMixin):
    """
    Store versioned template source and render declared fields in a tenant sandbox.

    Subclasses add fields to ``TEMPLATE_FIELDS`` and ``CACHABLE_FIELDS``.
    ``render_field`` loads a field by interface type from the active version.
    """

    TEMPLATE_BACKEND_DJANGO = "django"
    TEMPLATE_BACKEND_JIJNA = "jinja"
    TEMPLATE_FIELDS = {"template": "txt"}

    INTERFACE_TYPE_CHOICES = DefaultTemplateTypeChoices.choices
    CACHE_LOOKUP_FIELDS = ("interface_type",)
    CACHABLE_FIELDS = ("template",)

    is_active = models.BooleanField(default=True, null=False, blank=False)
    interface_type = models.CharField(
        max_length=255, null=False, blank=False, choices=INTERFACE_TYPE_CHOICES
    )
    template = models.TextField(
        verbose_name=_("Text Template content"), null=True, blank=True
    )

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        """Save the template, then invalidate its cached fields and source."""
        result = super().save(*args, **kwargs)
        self.invalidate_cached_fields()
        return result

    @classmethod
    def get_template_object(cls, interface_type: str) -> "BaseTemplateModel | None":
        """
        Return the latest active template object for ``interface_type``, or ``None``.
        """
        template_obj = (
            cls.objects.latest_qs(
                ("interface_type",), interface_type=interface_type, is_active=True
            )
            .distinct("interface_type")
            .first()
        )

        return template_obj

    @classmethod
    def get_template(cls, interface_type: str) -> dict:
        """
        Fetch the active serialized template dictionary for an interface type.

        Checks Redis cache first. If missing, queries the latest active record
        by semantic version, caches the result, and returns it.

        Args:
            interface_type: Category/interface identifier of the template.

        Returns:
            Dictionary containing the model's cached template fields.
        """
        cache_key = cls.get_cache_key(interface_type)
        if serialized_template := cache.get(cache_key, None):
            return serialized_template

        template_obj = cls.get_template_object(interface_type)

        serialized_template = (
            cls.serialize_for_cache(template_obj) if template_obj else {}
        )
        cache.set(
            cache_key,
            serialized_template,
            timeout=settings.CACHE_SMALL_TIMEOUT,
        )

        return serialized_template

    @classmethod
    def get_template_source(cls, interface_type: str, field: str = "template"):
        """Return one declared field from the active template for an interface type."""
        if field not in cls.TEMPLATE_FIELDS:
            raise ValueError(f"Unsupported template field: {field}")
        return cls.get_template(interface_type).get(field)

    @classmethod
    def render_field(
        cls, interface_type: str, context: dict, *, field: str = "template"
    ) -> str:
        """Render a named field through this model's tenant-bound Jinja loader."""
        if field not in cls.TEMPLATE_FIELDS:
            raise ValueError(f"Unsupported template field: {field}")
        extension = cls.TEMPLATE_FIELDS[field]
        name = f"{connection.schema_name}::{interface_type}::{field}.{extension}"
        return environment_for_model(cls).get_template(name).render(context)

    @classmethod
    def _render_using_django(
        cls, template: str, rendering_context: dict, **kwargs
    ) -> str:
        """
        Render using django env
        """
        context = Context(
            rendering_context, autoescape=False, use_l10n=True, use_tz=True
        )
        return Template(template).render(context)

    @classmethod
    def additional_jinja_filters(cls):
        """
        Return additional filters to register when this model's sandbox is created.
        """
        return None

    @classmethod
    def _render_using_jinja(
        cls, template: str, rendering_context: dict, **kwargs
    ) -> str:
        """
        Render raw source with this model's sandbox for legacy callers.

        Args:
            template (str): Raw template source to render.
            rendering_context (dict): Context data to be passed to template.
        """
        return (
            environment_for_model(cls).from_string(template).render(rendering_context)
        )

    @classmethod
    def render_template(
        cls,
        template: str,
        rendering_context: dict,
        backend: str | None = None,
        **kwargs,
    ) -> str:
        """
        Render raw source with the requested legacy backend.

        Use ``render_field`` for database templates, includes, and inheritance.

        Args:
            template (str): Raw template source to render.
            rendering_context (dict): Values available to the template.
            backend (str, optional): ``jinja`` by default, or ``django``.

        Returns:
            str: Rendered content.

        Raises:
            ImproperlyConfigured: If the backend is unsupported.
        """
        if backend is None:
            backend = cls.TEMPLATE_BACKEND_JIJNA

        if backend == cls.TEMPLATE_BACKEND_DJANGO:
            return cls._render_using_django(template, rendering_context, **kwargs)

        elif backend == cls.TEMPLATE_BACKEND_JIJNA:
            return cls._render_using_jinja(template, rendering_context, **kwargs)

        raise ImproperlyConfigured(
            f"Given backend is not configured, backend: {backend}"
        )
