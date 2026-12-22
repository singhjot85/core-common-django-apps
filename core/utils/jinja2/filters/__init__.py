from core.utils.jinja2.filters.currency import format_currency
from core.utils.jinja2.filters.dates import format_date, format_datetime
from core.utils.views.labels import resolve_labels

CORE_FILTERS = {
    "format_date": format_date,
    "format_datetime": format_datetime,
    "format_currency": format_currency,
    "currency": format_currency,
    "resolve_labels": resolve_labels,
}

CORE_SANDBOX_FILTERS = {
    "format_date": format_date,
    "format_datetime": format_datetime,
    "format_currency": format_currency,
    "currency": format_currency,
}

__all__ = [
    "CORE_SANDBOX_FILTERS",
    "CORE_FILTERS",
    "format_currency",
    "format_date",
    "format_datetime",
]
