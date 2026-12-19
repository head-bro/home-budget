"""Dates, plus parsing and formatting numbers the Polish way."""

import calendar
import datetime as dt
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .domain import CURRENCY_SYMBOLS

NBSP = " "
MONTHS_PL = [
    "styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec",
    "lipiec", "sierpień", "wrzesień", "październik", "listopad", "grudzień",
]


def today() -> dt.date:
    return dt.date.today()


def add_months(d: dt.date, months: int) -> dt.date:
    idx = d.month - 1 + months
    year, month = d.year + idx // 12, idx % 12 + 1
    return dt.date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def month_starts(start: dt.date, end: dt.date):
    d = start.replace(day=1)
    if d < start:
        d = add_months(d, 1)
    while d <= end:
        yield d
        d = add_months(d, 1)


def parse_decimal(raw: str | None, *, required: bool = False, field: str = "kwota") -> Decimal | None:
    """Accepts '1 234,56', '1234.56', '1 234'."""
    text = (raw or "").strip().replace(NBSP, "").replace(" ", "").replace("zł", "")
    if not text:
        if required:
            raise ValueError(f"Pole „{field}” jest wymagane.")
        return None
    if "," in text and "." in text:
        text = text.replace(".", "")
    text = text.replace(",", ".")
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ValueError(f"Nieprawidłowa liczba w polu „{field}”: {raw}") from None
    if not value.is_finite():
        raise ValueError(f"Nieprawidłowa liczba w polu „{field}”: {raw}")
    return value


def parse_date(raw: str | None, *, required: bool = True, field: str = "data") -> dt.date | None:
    text = (raw or "").strip()
    if not text:
        if required:
            raise ValueError(f"Pole „{field}” jest wymagane.")
        return None
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"Nieprawidłowa data w polu „{field}”: {raw}") from None


def fmt_num(value, decimals: int = 2) -> str:
    if value is None:
        return "—"
    q = Decimal(str(value)).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    text = f"{q:,.{decimals}f}".replace(",", NBSP).replace(".", ",")
    return text.replace("-", "−")


def fmt_money(value, currency: str = "PLN", decimals: int = 2) -> str:
    if value is None:
        return "—"
    return f"{fmt_num(value, decimals)}{NBSP}{CURRENCY_SYMBOLS.get(currency, currency)}"


def fmt_signed_money(value, currency: str = "PLN") -> str:
    if value is None:
        return "—"
    sign = "+" if Decimal(str(value)) > 0 else ""
    return sign + fmt_money(value, currency)


def fmt_pct(value, decimals: int = 1) -> str:
    if value is None:
        return "—"
    return f"{fmt_num(Decimal(str(value)) * 100, decimals)}{NBSP}%"


def fmt_date(value: dt.date | dt.datetime | None) -> str:
    if value is None:
        return "—"
    return value.strftime("%d.%m.%Y")


def fmt_month(value: dt.date) -> str:
    return f"{MONTHS_PL[value.month - 1]} {value.year}"
