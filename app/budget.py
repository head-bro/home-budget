"""Wydatki i dochody okresowe: terminy płatności, ekwiwalent miesięczny, plan na 12 miesięcy."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import Decimal

from .domain import FREQUENCIES
from .utils import add_months

ZERO = Decimal(0)


def period_months(item) -> int:
    return FREQUENCIES.get(item.frequency, ("", 1))[1]


def occurrences(item, start: dt.date, end: dt.date):
    """Terminy płatności w [start, end]. Liczone od daty pierwszej płatności, bez dryfu dni."""
    step = period_months(item)
    k = 0
    # przeskok bliżej początku zakresu
    if item.start_date < start:
        months_between = (start.year - item.start_date.year) * 12 + start.month - item.start_date.month
        k = max(0, months_between // step - 1)
    while True:
        d = add_months(item.start_date, k * step)
        if d > end or (item.end_date and d > item.end_date):
            return
        if d >= start:
            yield d
        k += 1


def next_due(item, today: dt.date) -> dt.date | None:
    far = add_months(today, 12 * 5)
    return next(occurrences(item, today, far), None)


@dataclass
class ItemView:
    item: object
    rate: Decimal | None  # kurs do PLN
    monthly_pln: Decimal | None  # ekwiwalent miesięczny (rezerwa celowa)
    amount_pln: Decimal | None
    next_due: dt.date | None


def item_views(items, book, today: dt.date) -> list[ItemView]:
    out = []
    for it in items:
        rate = book.rate(it.currency, today)
        amount_pln = it.amount * rate if rate is not None else None
        monthly = amount_pln / period_months(it) if amount_pln is not None else None
        out.append(ItemView(it, rate, monthly, amount_pln, next_due(it, today)))
    return out


def is_current(item, today: dt.date) -> bool:
    return item.is_active and (item.end_date is None or item.end_date >= today)


def monthly_plan(views: list[ItemView], today: dt.date, months: int = 12) -> list[dict]:
    """Ile faktycznie trzeba zapłacić / ile wpłynie w kolejnych miesiącach kalendarzowych."""
    first = today.replace(day=1)
    plan = []
    for m in range(months):
        start = add_months(first, m)
        end = add_months(start, 1) - dt.timedelta(days=1)
        expenses, income, items = ZERO, ZERO, []
        for v in views:
            if v.amount_pln is None or not v.item.is_active:
                continue
            for d in occurrences(v.item, start, end):
                if v.item.direction == "income":
                    income += v.amount_pln
                else:
                    expenses += v.amount_pln
                    if period_months(v.item) > 1:
                        items.append((d, v.item.name, v.amount_pln))
        plan.append({"month": start, "expenses": expenses, "income": income,
                     "balance": income - expenses, "irregular": items})
    return plan
