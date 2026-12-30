"""
Locale-aware Babel formatting filters for the billing template sandbox.
"""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from babel.dates import format_date as babel_format_date
from babel.numbers import (
    format_currency as babel_format_currency,
    format_decimal as babel_format_decimal,
)


def money(
    value: Decimal | int | str | None,
    currency: str,
    locale: str = "en_US",
) -> str:
    """
    Format a monetary amount using Babel CLDR rules for currency and locale.

    Falls back to an explicit ValueError for non-numeric inputs rather than
    silently returning unformatted text.
    """
    if value is None:
        return ""
    try:
        amount = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid monetary value: {value!r}") from exc
    return babel_format_currency(amount, currency, locale=locale)


def format_date(
    value: date | datetime | str | None,
    locale: str = "en_US",
    fmt: str = "medium",
) -> str:
    """
    Format a date, datetime, or ISO string using Babel locale conventions.
    """
    if value is None or value == "":
        return ""
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value).date()
    elif isinstance(value, datetime):
        parsed = value.date()
    else:
        parsed = value
    return babel_format_date(parsed, format=fmt, locale=locale)


def number(
    value: Decimal | int | float | str | None,
    locale: str = "en_US",
) -> str:
    """
    Format a quantity or numeric value using Babel locale grouping rules.
    """
    if value is None:
        return ""
    try:
        numeric = value if isinstance(value, Decimal) else Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid numeric value: {value!r}") from exc
    return babel_format_decimal(numeric, locale=locale)


BILLING_JINJA_FILTERS: dict[str, object] = {
    "money": money,
    "date": format_date,
    "number": number,
}
