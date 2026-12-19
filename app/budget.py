"""Recurring expenses and income: due dates, monthly equivalent, 12-month plan."""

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
    """Due dates in [start, end]. Counted from the first payment date, without day drift."""
    step = period_months(item)
    k = 0
    # jump closer to the start of the range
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


def amount_on(item, day: dt.date) -> Decimal:
    """Amount in force on `day`: the latest change effective on or before it, else the base amount."""
    amount = item.amount
    for ch in sorted(item.amount_changes, key=lambda c: c.valid_from):
        if ch.valid_from > day:
            break
        amount = ch.amount
    return amount


def next_change(item, day: dt.date):
    """First scheduled amount change effective after `day`."""
    return min((c for c in item.amount_changes if c.valid_from > day), key=lambda c: c.valid_from, default=None)


def next_due(item, today: dt.date) -> dt.date | None:
    far = add_months(today, 12 * 5)
    return next(occurrences(item, today, far), None)


@dataclass
class ItemView:
    item: object
    rate: Decimal | None  # rate to PLN
    monthly_pln: Decimal | None  # monthly equivalent (sinking fund)
    amount_pln: Decimal | None
    next_due: dt.date | None
    amount: Decimal  # amount in force today, in the item's currency
    next_change: object | None  # next scheduled RecurringAmountChange

    def pln(self, amount: Decimal) -> Decimal | None:
        return amount * self.rate if self.rate is not None else None


def item_views(items, book, today: dt.date) -> list[ItemView]:
    out = []
    for it in items:
        rate = book.rate(it.currency, today)
        amount = amount_on(it, today)
        amount_pln = amount * rate if rate is not None else None
        monthly = amount_pln / period_months(it) if amount_pln is not None else None
        out.append(ItemView(it, rate, monthly, amount_pln, next_due(it, today), amount, next_change(it, today)))
    return out


def is_current(item, today: dt.date) -> bool:
    return item.is_active and (item.end_date is None or item.end_date >= today)


def monthly_plan(views: list[ItemView], today: dt.date, months: int = 12) -> list[dict]:
    """How much actually has to be paid / will come in during the following calendar months."""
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
                # each payment uses the amount in force on its due date
                amount = v.pln(amount_on(v.item, d))
                if v.item.direction == "income":
                    income += amount
                else:
                    expenses += amount
                    if period_months(v.item) > 1:
                        items.append((d, v.item.name, amount))
        plan.append({"month": start, "expenses": expenses, "income": income,
                     "balance": income - expenses, "irregular": items})
    return plan
