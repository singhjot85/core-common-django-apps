"""
DRF viewsets for tenant-scoped billing REST APIs under ``/api/billing/``.

Provides CRUD endpoints for parties (with nested tax IDs), tax rates,
templates, and document series, plus immutable issuance, PDF download, and
staff-only rerender endpoints for invoices and receipts.
"""

from datetime import datetime
from typing import TYPE_CHECKING

from django.core.files.storage import FileSystemStorage
from django.db import IntegrityError, connection
from django.db.models import Q
from django.http import FileResponse, HttpResponse, HttpResponseRedirect
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework_nested.viewsets import NestedViewSetMixin

from core.apps.billing import (
    get_document_series_model,
    get_invoice_model,
    get_invoice_template_model,
    get_party_model,
    get_party_tax_id_model,
    get_receipt_model,
    get_tax_rate_model,
)
from core.apps.billing.api.serializers import (
    BillingStatusResponseSerializer,
    DocumentSeriesSerializer,
    InvoiceCreateSerializer,
    InvoiceDetailSerializer,
    InvoiceListSerializer,
    InvoiceTemplateSerializer,
    PartySerializer,
    PartyTaxIdSerializer,
    ReceiptCreateSerializer,
    ReceiptDetailSerializer,
    ReceiptListSerializer,
    TaxRateSerializer,
)
from core.apps.billing.constants import BillingRenderStatus
from core.apps.billing.services import (
    BillingConflictError,
    BillingNotFoundError,
    BillingValidationError,
    issue_invoice,
    issue_receipt,
)

if TYPE_CHECKING:
    from django.db.models import QuerySet
    from rest_framework import serializers
    from rest_framework.request import Request

    from core.apps.billing.models_abstract import (
        AbstractBillingDocumentSeries,
        AbstractBillingFinancialDocument,
        AbstractBillingInvoice,
        AbstractBillingInvoiceTemplate,
        AbstractBillingParty,
        AbstractBillingPartyTaxId,
        AbstractBillingReceipt,
        AbstractBillingTaxRate,
    )

Party: type["AbstractBillingParty"] = get_party_model()
PartyTaxId: type["AbstractBillingPartyTaxId"] = get_party_tax_id_model()
TaxRate: type["AbstractBillingTaxRate"] = get_tax_rate_model()
InvoiceTemplate: type["AbstractBillingInvoiceTemplate"] = get_invoice_template_model()
DocumentSeries: type["AbstractBillingDocumentSeries"] = get_document_series_model()
Invoice: type["AbstractBillingInvoice"] = get_invoice_model()
Receipt: type["AbstractBillingReceipt"] = get_receipt_model()

RETRY_AFTER_SECONDS = "5"


def _parse_bool_param(value: str | None) -> bool | None:
    """
    Parse a ``true``/``false`` query parameter into a boolean, or ``None``.
    """
    if value is None:
        return None
    lowered = value.strip().lower()
    if lowered in {"true", "1", "yes"}:
        return True
    if lowered in {"false", "0", "no"}:
        return False
    return None


def _parse_date_or_datetime(value: str | None) -> datetime | None:
    """
    Parse an ISO date or datetime query parameter string, returning ``None`` if invalid.
    """
    if not value:
        return None
    parsed_dt = parse_datetime(value)
    if parsed_dt is not None:
        return parsed_dt
    parsed_d = parse_date(value)
    if parsed_d is not None:
        return datetime.combine(parsed_d, datetime.min.time(), tzinfo=timezone.utc)
    return None


def _service_error_response(exc: Exception) -> Response:
    """
    Map a billing service domain exception to its DRF ``Response``.
    """
    if isinstance(exc, BillingNotFoundError):
        return Response({"detail": exc.detail}, status=status.HTTP_404_NOT_FOUND)
    if isinstance(exc, BillingConflictError):
        return Response({"detail": exc.detail}, status=status.HTTP_409_CONFLICT)
    if isinstance(exc, BillingValidationError):
        return Response({"detail": exc.detail}, status=status.HTTP_400_BAD_REQUEST)
    raise exc


def _apply_issued_date_filters(
    queryset: "QuerySet",
    params: dict[str, str],
) -> "QuerySet":
    """
    Apply ``issued_after`` and ``issued_before`` query filters to a document queryset.
    """
    issued_after = _parse_date_or_datetime(params.get("issued_after"))
    if issued_after is not None:
        queryset = queryset.filter(issued_at__gte=issued_after)
    issued_before = _parse_date_or_datetime(params.get("issued_before"))
    if issued_before is not None:
        queryset = queryset.filter(issued_at__lte=issued_before)
    return queryset


class PartyViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    Manage reusable billing parties within the active tenant schema.

    Permissions: authenticated users. ``DELETE`` performs a soft delete.

    API details:
    - GET ``/api/billing/parties/``
        - **200**: List parties (filters: ``party_type``, ``search``).
    - POST ``/api/billing/parties/``
        - **201**: Party created.
        - **400**: Invalid payload or address schema.
    - GET ``/api/billing/parties/{id}/``
        - **200**: Party details including tax IDs.
        - **404**: Party not found.
    - PATCH ``/api/billing/parties/{id}/``
        - **200**: Party updated.
    - DELETE ``/api/billing/parties/{id}/``
        - **204**: Party soft-deleted.
    """

    queryset = Party.available_objects.prefetch_related("tax_ids").order_by("name")
    serializer_class = PartySerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    @extend_schema(
        parameters=[
            OpenApiParameter("party_type", str, required=False),
            OpenApiParameter("search", str, required=False),
        ]
    )
    def list(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        List active billing parties with optional type and search filters.
        """
        return super().list(request, *args, **kwargs)

    def get_queryset(self) -> "QuerySet[AbstractBillingParty]":
        """
        Apply ``party_type`` and ``search`` filters to active parties.
        """
        queryset = super().get_queryset()
        party_type = self.request.query_params.get("party_type")
        if party_type:
            queryset = queryset.filter(party_type=party_type)
        search = self.request.query_params.get("search")
        if search:
            queryset = queryset.filter(
                Q(name__icontains=search)
                | Q(legal_name__icontains=search)
                | Q(email__icontains=search)
            )
        return queryset

    def perform_destroy(self, instance: "AbstractBillingParty") -> None:
        """
        Soft-delete the party while recording the acting user.
        """
        instance.delete(request=self.request)


class PartyTaxIdViewSet(
    NestedViewSetMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """
    List and add encrypted tax identifiers nested under a billing party.

    Permissions: authenticated users.

    API details:
    - GET ``/api/billing/parties/{party_pk}/tax-ids/``
        - **200**: Tax IDs belonging to the party.
        - **404**: Parent party not found.
    - POST ``/api/billing/parties/{party_pk}/tax-ids/``
        - **201**: Tax ID created.
        - **400**: Invalid scheme or value.
        - **404**: Parent party not found.
        - **409**: Duplicate scheme for this party.
    """

    queryset = PartyTaxId.available_objects.select_related("party").order_by("scheme")
    serializer_class = PartyTaxIdSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]
    parent_lookup_kwargs = {"party_pk": "party_id"}

    def get_party(self) -> "AbstractBillingParty":
        """
        Resolve the active parent party from URL kwargs or raise 404.
        """
        return get_object_or_404(
            Party.available_objects, pk=self.kwargs.get("party_pk")
        )

    def get_queryset(self) -> "QuerySet[AbstractBillingPartyTaxId]":
        """
        Scope tax IDs to the parent party after verifying it exists.
        """
        if getattr(self, "swagger_fake_view", False):
            return super().get_queryset()
        self.get_party()
        return super().get_queryset()

    def create(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        Create a tax ID on the parent party, returning 409 on duplicate scheme.
        """
        party = self.get_party()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            serializer.save(party=party)
        except IntegrityError:
            return Response(
                {"detail": "A tax ID with this scheme already exists for this party."},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(serializer.data, status=status.HTTP_201_CREATED)


class TaxRateViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """
    Manage dated flat-percentage tax rate brackets.

    Permissions: authenticated users. Only ``valid_to`` and ``is_active`` may
    be updated on PATCH; immutable fields return HTTP 400.

    API details:
    - GET ``/api/billing/tax-rates/``
        - **200**: List tax rates (filters: ``country``, ``issuer``, ``is_active``, ``tax_type``).
    - POST ``/api/billing/tax-rates/``
        - **201**: Tax rate created.
    - GET ``/api/billing/tax-rates/{id}/``
        - **200**: Tax rate details.
    - PATCH ``/api/billing/tax-rates/{id}/``
        - **200**: Updated ``valid_to`` or ``is_active``.
        - **400**: Attempted to modify an immutable field or invalid date range.
    """

    queryset = TaxRate.available_objects.select_related("issuer").order_by(
        "country", "name", "-valid_from"
    )
    serializer_class = TaxRateSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "patch", "head", "options"]

    @extend_schema(
        parameters=[
            OpenApiParameter("country", str, required=False),
            OpenApiParameter("issuer", str, required=False),
            OpenApiParameter("is_active", bool, required=False),
            OpenApiParameter("tax_type", str, required=False),
        ]
    )
    def list(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        List tax rates with optional country, issuer, active, and type filters.
        """
        return super().list(request, *args, **kwargs)

    def get_queryset(self) -> "QuerySet[AbstractBillingTaxRate]":
        """
        Filter tax rates by ``country``, ``issuer``, ``is_active``, and ``tax_type``.
        """
        queryset = super().get_queryset()
        params = self.request.query_params
        if country := params.get("country"):
            queryset = queryset.filter(country=country.upper())
        if issuer := params.get("issuer"):
            queryset = queryset.filter(issuer_id=issuer)
        if tax_type := params.get("tax_type"):
            queryset = queryset.filter(tax_type=tax_type)
        is_active = _parse_bool_param(params.get("is_active"))
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active)
        return queryset


class InvoiceTemplateViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    List, create, and retrieve immutable billing template versions.

    Permissions: authenticated users. PUT, PATCH, and DELETE return HTTP 405.

    API details:
    - GET ``/api/billing/templates/``
        - **200**: List templates (filters: ``doc_type``, ``name``, ``is_active``).
    - POST ``/api/billing/templates/``
        - **201**: New template version created.
    - GET ``/api/billing/templates/{id}/``
        - **200**: Template details.
    """

    queryset = InvoiceTemplate.available_objects.order_by(
        "interface_type", "name", "-version"
    )
    serializer_class = InvoiceTemplateSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(
        parameters=[
            OpenApiParameter("doc_type", str, required=False),
            OpenApiParameter("name", str, required=False),
            OpenApiParameter("is_active", bool, required=False),
        ]
    )
    def list(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        List billing templates with optional type, name, and active filters.
        """
        return super().list(request, *args, **kwargs)

    def get_queryset(self) -> "QuerySet[AbstractBillingInvoiceTemplate]":
        """
        Filter templates by ``doc_type``, ``name``, and ``is_active``.
        """
        queryset = super().get_queryset()
        params = self.request.query_params
        if doc_type := params.get("doc_type"):
            queryset = queryset.filter(interface_type=doc_type)
        if name := params.get("name"):
            queryset = queryset.filter(name=name)
        is_active = _parse_bool_param(params.get("is_active"))
        if is_active is not None:
            queryset = queryset.filter(is_active=is_active)
        return queryset


class DocumentSeriesViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """
    List and create sequential document numbering series.

    Permissions: authenticated users.

    API details:
    - GET ``/api/billing/series/``
        - **200**: List numbering series (filters: ``doc_type``, ``issuer``).
    - POST ``/api/billing/series/``
        - **201**: Numbering series created.
    """

    queryset = DocumentSeries.available_objects.select_related("issuer").order_by(
        "doc_type", "prefix"
    )
    serializer_class = DocumentSeriesSerializer
    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(
        parameters=[
            OpenApiParameter("doc_type", str, required=False),
            OpenApiParameter("issuer", str, required=False),
        ]
    )
    def list(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        List numbering series with optional ``doc_type`` and ``issuer`` filters.
        """
        return super().list(request, *args, **kwargs)

    def get_queryset(self) -> "QuerySet[AbstractBillingDocumentSeries]":
        """
        Filter numbering series by ``doc_type`` and ``issuer``.
        """
        queryset = super().get_queryset()
        params = self.request.query_params
        if doc_type := params.get("doc_type"):
            queryset = queryset.filter(doc_type=doc_type)
        if issuer := params.get("issuer"):
            queryset = queryset.filter(issuer_id=issuer)
        return queryset


class BaseDocumentViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    viewsets.GenericViewSet,
):
    """
    Shared read-only base viewset with PDF download and rerender actions.

    Subclasses implement ``create`` to issue immutable financial documents.
    PUT, PATCH, and DELETE are disallowed (HTTP 405).
    """

    permission_classes = [permissions.IsAuthenticated]
    http_method_names = ["get", "post", "head", "options"]

    @extend_schema(
        responses={
            200: OpenApiResponse(
                description="PDF attachment (local FileSystemStorage)."
            ),
            202: BillingStatusResponseSerializer,
            302: OpenApiResponse(
                description="Redirect to storage URL (external storage)."
            ),
            404: OpenApiResponse(description="Document not found."),
            409: BillingStatusResponseSerializer,
        }
    )
    @action(detail=True, methods=["get"], url_path="pdf")
    def pdf(self, request: "Request", pk: str | None = None) -> HttpResponse | Response:
        """
        Serve the rendered PDF or report its current asynchronous render state.

        Returns ``302`` to ``storage.url()`` for non-local storages, streams a
        ``FileResponse`` attachment for local ``FileSystemStorage``, returns
        ``202`` with ``Retry-After`` when pending or re-queued for a missing
        file, and returns ``409`` when rendering failed.
        """
        doc: AbstractBillingFinancialDocument = self.get_object()
        if doc.render_status == BillingRenderStatus.FAILED:
            return Response(
                {
                    "detail": doc.render_error or "PDF rendering failed.",
                    "code": "render_failed",
                    "render_status": doc.render_status,
                },
                status=status.HTTP_409_CONFLICT,
            )
        if doc.render_status == BillingRenderStatus.PENDING:
            return Response(
                {
                    "detail": "PDF rendering is pending.",
                    "render_status": doc.render_status,
                },
                status=status.HTTP_202_ACCEPTED,
                headers={"Retry-After": RETRY_AFTER_SECONDS},
            )
        if doc.has_ready_file():
            return _serve_ready_pdf(doc)

        doc.enqueue_render_document(
            idempotency_key=f"billing-requeue:{connection.schema_name}:{doc.DOC_TYPE}:{doc.pk}:{timezone.now().timestamp()}"
        )
        return Response(
            {
                "detail": "Stored PDF file is missing; rendering has been re-queued.",
                "render_status": doc.render_status,
            },
            status=status.HTTP_202_ACCEPTED,
            headers={"Retry-After": RETRY_AFTER_SECONDS},
        )

    @extend_schema(
        request=None,
        responses={
            202: BillingStatusResponseSerializer,
            403: OpenApiResponse(description="Staff privileges required."),
            404: OpenApiResponse(description="Document not found."),
            409: BillingStatusResponseSerializer,
        },
    )
    @action(
        detail=True,
        methods=["post"],
        url_path="rerender",
        permission_classes=[permissions.IsAuthenticated, permissions.IsAdminUser],
    )
    def rerender(self, request: "Request", pk: str | None = None) -> Response:
        """
        Re-queue PDF rendering for a failed or missing-file document (staff only).

        Never re-renders a document that is already ``ready`` with an existing
        file in storage.
        """
        doc: AbstractBillingFinancialDocument = self.get_object()
        if not doc.needs_render_requeue():
            return Response(
                {
                    "detail": "Document PDF is already ready.",
                    "render_status": doc.render_status,
                },
                status=status.HTTP_409_CONFLICT,
            )
        doc.enqueue_render_document(
            idempotency_key=f"billing-rerender:{connection.schema_name}:{doc.DOC_TYPE}:{doc.pk}:{timezone.now().timestamp()}"
        )
        return Response(
            {
                "detail": "PDF rendering re-queued.",
                "render_status": doc.render_status,
            },
            status=status.HTTP_202_ACCEPTED,
        )

    @extend_schema(
        request=None,
        responses={
            202: BillingStatusResponseSerializer,
            404: OpenApiResponse(description="Document not found."),
            409: BillingStatusResponseSerializer,
        },
    )
    @action(detail=True, methods=["post"], url_path="send")
    def send(self, request: "Request", pk: str | None = None) -> Response:
        """
        Queue email delivery for a document whose PDF is already ``ready``.

        Returns ``409`` if the PDF is not ready or its stored file is missing.
        """
        doc: AbstractBillingFinancialDocument = self.get_object()
        if not doc.has_ready_file():
            return Response(
                {
                    "detail": "Document PDF must be ready before sending by email.",
                    "code": "pdf_not_ready",
                    "render_status": doc.render_status,
                },
                status=status.HTTP_409_CONFLICT,
            )
        doc.enqueue_send_email(
            idempotency_key=f"billing-email-manual:{connection.schema_name}:{doc.DOC_TYPE}:{doc.pk}:{timezone.now().timestamp()}"
        )
        return Response(
            {
                "detail": "Document email delivery queued.",
                "render_status": doc.render_status,
            },
            status=status.HTTP_202_ACCEPTED,
        )


def _serve_ready_pdf(doc: "AbstractBillingFinancialDocument") -> HttpResponse:
    """
    Return a local attachment ``FileResponse`` or ``302`` redirect to storage URL.
    """
    storage = doc.document.storage
    if isinstance(storage, FileSystemStorage):
        return FileResponse(
            doc.document.open("rb"),
            as_attachment=True,
            filename=f"{doc.pk}.pdf",
            content_type="application/pdf",
        )
    return HttpResponseRedirect(storage.url(doc.document.name))


class InvoiceViewSet(BaseDocumentViewSet):
    """
    Issue and retrieve immutable invoices, and manage their PDF rendering.

    Permissions: authenticated users (``rerender`` requires staff).
    PUT, PATCH, and DELETE return HTTP 405.

    API details:
    - POST ``/api/billing/invoices/``
        - **201**: Invoice issued and PDF render queued.
        - **200**: Identical idempotent retry with matching client ``id``.
        - **400**: Invalid payload, series/template type, or tax rate rule.
        - **404**: Referenced series, template, party, or tax rate not found.
        - **409**: Conflicting payload for an existing client ``id``.
    - GET ``/api/billing/invoices/``
        - **200**: List invoices.
    - GET ``/api/billing/invoices/{id}/``
        - **200**: Full invoice detail including ``payload``.
    """

    queryset = Invoice.available_objects.select_related(
        "series", "template", "issuer", "recipient"
    ).order_by("-issued_at", "-created")
    serializer_class = InvoiceListSerializer

    def get_serializer_class(self) -> type["serializers.Serializer"]:
        """
        Select input, list, or detail serializer matching the current action.
        """
        if self.action == "create":
            return InvoiceCreateSerializer
        if self.action == "retrieve":
            return InvoiceDetailSerializer
        return InvoiceListSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("status", str, required=False),
            OpenApiParameter("recipient", str, required=False),
            OpenApiParameter("issuer", str, required=False),
            OpenApiParameter("number", str, required=False),
            OpenApiParameter("issued_after", str, required=False),
            OpenApiParameter("issued_before", str, required=False),
        ]
    )
    def list(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        List invoices with explicit status, party, number, and date filters.
        """
        return super().list(request, *args, **kwargs)

    def get_queryset(self) -> "QuerySet[AbstractBillingInvoice]":
        """
        Filter invoices by ``status``, ``recipient``, ``issuer``, ``number``, and issue date.
        """
        queryset = super().get_queryset()
        params = self.request.query_params
        if inv_status := params.get("status"):
            queryset = queryset.filter(status=inv_status)
        if recipient := params.get("recipient"):
            queryset = queryset.filter(recipient_id=recipient)
        if issuer := params.get("issuer"):
            queryset = queryset.filter(issuer_id=issuer)
        if number := params.get("number"):
            queryset = queryset.filter(number=number)
        return _apply_issued_date_filters(queryset, params)

    @extend_schema(
        request=InvoiceCreateSerializer,
        responses={
            200: InvoiceDetailSerializer,
            201: InvoiceDetailSerializer,
            400: OpenApiResponse(description="Validation error."),
            404: OpenApiResponse(description="Referenced resource not found."),
            409: OpenApiResponse(description="Idempotency conflict."),
        },
    )
    def create(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        Issue a new invoice or return the matching existing one on idempotent retry.
        """
        serializer = InvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            invoice, created = issue_invoice(serializer.validated_data)
        except (
            BillingNotFoundError,
            BillingConflictError,
            BillingValidationError,
        ) as exc:
            return _service_error_response(exc)
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(InvoiceDetailSerializer(invoice).data, status=response_status)


class ReceiptViewSet(BaseDocumentViewSet):
    """
    Issue and retrieve immutable receipts, and manage their PDF rendering.

    Permissions: authenticated users (``rerender`` requires staff).
    PUT, PATCH, and DELETE return HTTP 405.

    API details:
    - POST ``/api/billing/receipts/``
        - **201**: Receipt issued and PDF render queued.
        - **200**: Identical idempotent retry with matching client ``id``.
        - **400**: Invalid payload or standalone lines with linked invoice.
        - **404**: Referenced series, template, invoice, or party not found.
        - **409**: Conflicting client ``id`` or duplicate ``payment_ref``.
    - GET ``/api/billing/receipts/``
        - **200**: List receipts.
    - GET ``/api/billing/receipts/{id}/``
        - **200**: Full receipt detail including ``payload``.
    """

    queryset = Receipt.available_objects.select_related(
        "series", "template", "invoice", "issuer", "recipient"
    ).order_by("-issued_at", "-created")
    serializer_class = ReceiptListSerializer

    def get_serializer_class(self) -> type["serializers.Serializer"]:
        """
        Select input, list, or detail serializer matching the current action.
        """
        if self.action == "create":
            return ReceiptCreateSerializer
        if self.action == "retrieve":
            return ReceiptDetailSerializer
        return ReceiptListSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("invoice", str, required=False),
            OpenApiParameter("recipient", str, required=False),
            OpenApiParameter("issuer", str, required=False),
            OpenApiParameter("payment_ref", str, required=False),
            OpenApiParameter("issued_after", str, required=False),
            OpenApiParameter("issued_before", str, required=False),
        ]
    )
    def list(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        List receipts with explicit invoice, party, payment reference, and date filters.
        """
        return super().list(request, *args, **kwargs)

    def get_queryset(self) -> "QuerySet[AbstractBillingReceipt]":
        """
        Filter receipts by ``invoice``, ``recipient``, ``issuer``, ``payment_ref``, and issue date.
        """
        queryset = super().get_queryset()
        params = self.request.query_params
        if invoice := params.get("invoice"):
            queryset = queryset.filter(invoice_id=invoice)
        if recipient := params.get("recipient"):
            queryset = queryset.filter(recipient_id=recipient)
        if issuer := params.get("issuer"):
            queryset = queryset.filter(issuer_id=issuer)
        if payment_ref := params.get("payment_ref"):
            queryset = queryset.filter(payment_ref=payment_ref)
        return _apply_issued_date_filters(queryset, params)

    @extend_schema(
        request=ReceiptCreateSerializer,
        responses={
            200: ReceiptDetailSerializer,
            201: ReceiptDetailSerializer,
            400: OpenApiResponse(description="Validation error."),
            404: OpenApiResponse(description="Referenced resource not found."),
            409: OpenApiResponse(description="Idempotency or payment_ref conflict."),
        },
    )
    def create(self, request: "Request", *args: object, **kwargs: object) -> Response:
        """
        Issue a new receipt or return the matching existing one on idempotent retry.
        """
        serializer = ReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            receipt, created = issue_receipt(serializer.validated_data)
        except (
            BillingNotFoundError,
            BillingConflictError,
            BillingValidationError,
        ) as exc:
            return _service_error_response(exc)
        response_status = status.HTTP_201_CREATED if created else status.HTTP_200_OK
        return Response(ReceiptDetailSerializer(receipt).data, status=response_status)
