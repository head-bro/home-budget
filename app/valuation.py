"""Instrument valuation over time and net worth aggregation."""

from __future__ import annotations

import datetime as dt
from bisect import bisect_right
from dataclasses import dataclass, field
from decimal import Decimal

from . import config
from .rates import RateBook
from .utils import month_starts

ZERO = Decimal(0)


@dataclass
class Point:
    date: dt.date
    balance: Decimal  # balance in the instrument's currency; for metals: grams of fine metal
    contributions: Decimal  # net contributions (capital put in); in PLN for metals


def balance_points(entries, metal: bool) -> list[Point]:
    """Instrument state after each day that has an entry. `entries` sorted by (date, id)."""
    bal, contrib = ZERO, ZERO
    points: list[Point] = []
    for e in entries:
        first = not points
        if metal:
            qty, amount = e.quantity or ZERO, e.amount or ZERO
            if e.type == "deposit":
                bal, contrib = bal + qty, contrib + amount
            elif e.type == "withdrawal":
                bal, contrib = bal - qty, contrib - amount
            else:
                bal = qty
                if first or e.amount is not None:
                    contrib = amount if e.amount is not None else contrib
        else:
            amount = e.amount or ZERO
            if e.type == "deposit":
                bal, contrib = bal + amount, contrib + amount
            elif e.type == "withdrawal":
                bal, contrib = bal - amount, contrib - amount
            else:
                bal = amount
                if first:  # the first balance counts as initial capital, not as a gain
                    contrib = amount
        point = Point(e.date, bal, contrib)
        if points and points[-1].date == e.date:
            points[-1] = point
        else:
            points.append(point)
    return points


class History:
    """History of a single instrument, with a PLN valuation for any day."""

    def __init__(self, inst, book: RateBook):
        self.inst = inst
        self.book = book
        self.entries = inst.active_entries
        self.points = balance_points(self.entries, inst.is_metal)
        self._dates = [p.date for p in self.points]

    @property
    def first_date(self) -> dt.date | None:
        return self._dates[0] if self._dates else None

    @property
    def last_date(self) -> dt.date | None:
        return self._dates[-1] if self._dates else None

    def point_at(self, d: dt.date) -> Point | None:
        i = bisect_right(self._dates, d)
        return self.points[i - 1] if i else None

    def balance_at(self, d: dt.date) -> Decimal:
        p = self.point_at(d)
        return p.balance if p else ZERO

    def value_pln(self, d: dt.date) -> Decimal | None:
        """Value in PLN (positive for liabilities; `signed_value_pln` applies the sign)."""
        bal = self.balance_at(d)
        if bal == 0:
            return ZERO
        rate = self.book.rate(self.inst.rate_code, d)
        return None if rate is None else bal * rate

    def signed_value_pln(self, d: dt.date) -> Decimal | None:
        v = self.value_pln(d)
        if v is None:
            return None
        return -v if self.inst.is_liability else v


@dataclass
class Snapshot:
    inst: object
    history: History
    balance: Decimal
    value_pln: Decimal | None
    contributions: Decimal
    result: Decimal | None  # gain/loss = value − net contributions (in the instrument's currency, PLN for metals)
    result_pct: Decimal | None
    last_update: dt.date | None
    stale: bool


def snapshot(h: History, d: dt.date) -> Snapshot:
    inst = h.inst
    p = h.point_at(d)
    balance = p.balance if p else ZERO
    contrib = p.contributions if p else ZERO
    value = h.value_pln(d)
    result = result_pct = None
    if not inst.is_liability and p is not None:
        if inst.is_metal:
            result = (value - contrib) if (value is not None and contrib) else None
        else:
            result = balance - contrib
        if result is not None and contrib > 0:
            result_pct = result / contrib
    stale = (
        not inst.is_metal
        and h.last_date is not None
        and balance != 0
        and (d - h.last_date).days > config.STALE_AFTER_DAYS
    )
    return Snapshot(inst, h, balance, value, contrib, result, result_pct, h.last_date, stale)


@dataclass
class Totals:
    assets: Decimal = ZERO
    liabilities: Decimal = ZERO
    liquid: Decimal = ZERO
    incomplete: bool = False  # a rate is missing for some instrument

    @property
    def net(self) -> Decimal:
        return self.assets - self.liabilities


def totals_at(histories: list[History], d: dt.date) -> Totals:
    t = Totals()
    for h in histories:
        v = h.value_pln(d)
        if v is None:
            t.incomplete = True
            continue
        if h.inst.is_liability:
            t.liabilities += v
        else:
            t.assets += v
            if h.inst.is_liquid:
                t.liquid += v
    return t


def series_dates(histories: list[History], start: dt.date, end: dt.date, dense: bool | None = None) -> list[dt.date]:
    dates = {start, end}
    for h in histories:
        dates.update(p.date for p in h.points if start <= p.date <= end)
    dates.update(month_starts(start, end))
    if dense is None:
        dense = any(h.inst.rate_code != "PLN" and h.points for h in histories)
    if dense:  # rates change daily, so sample weekly
        d = start
        while d <= end:
            dates.add(d)
            d += dt.timedelta(days=7)
    return sorted(dates)


def net_worth_series(histories: list[History], dates: list[dt.date]) -> dict:
    out = {"dates": [], "assets": [], "liabilities": [], "net": [], "liquid": []}
    for d in dates:
        t = totals_at(histories, d)
        out["dates"].append(d.isoformat())
        out["assets"].append(float(t.assets))
        out["liabilities"].append(float(t.liabilities))
        out["net"].append(float(t.net))
        out["liquid"].append(float(t.liquid))
    return out


def instrument_series(h: History, end: dt.date) -> dict:
    """Chart data for a single instrument: PLN value, balance in its currency and net contributions."""
    if not h.points:
        return {"dates": [], "value": [], "balance": [], "contributions": []}
    dense = h.inst.rate_code != "PLN"
    dates = series_dates([h], h.first_date, max(end, h.first_date), dense=dense)
    out = {"dates": [], "value": [], "balance": [], "contributions": []}
    for d in dates:
        p = h.point_at(d)
        v = h.value_pln(d)
        out["dates"].append(d.isoformat())
        out["value"].append(None if v is None else float(v))
        out["balance"].append(float(p.balance) if p else 0.0)
        out["contributions"].append(float(p.contributions) if p else 0.0)
    return out


@dataclass
class Portfolio:
    histories: list[History]
    book: RateBook
    today: dt.date
    snapshots: list[Snapshot] = field(default_factory=list)

    @property
    def start(self) -> dt.date | None:
        dates = [h.first_date for h in self.histories if h.first_date]
        return min(dates) if dates else None


def build_portfolio(db, instruments, today: dt.date | None = None) -> Portfolio:
    today = today or dt.date.today()
    codes = {i.rate_code for i in instruments}
    first = [e.date for i in instruments for e in i.active_entries]
    start = min(first) if first else today
    book = RateBook(db, codes, start, today)
    histories = [History(i, book) for i in instruments]
    pf = Portfolio(histories, book, today)
    pf.snapshots = [snapshot(h, today) for h in histories]
    return pf


def filter_by_owner(instruments, owner: str):
    """owner: 'all' | 'shared' | user id (as text)."""
    if owner in ("", "all", None):
        return list(instruments)
    if owner == "shared":
        return [i for i in instruments if i.owner_id is None]
    try:
        uid = int(owner)
    except ValueError:
        return list(instruments)
    return [i for i in instruments if i.owner_id == uid]
