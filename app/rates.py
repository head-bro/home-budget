"""Exchange rates and gold price from the public NBP API (no key), cached locally in the database.

- currencies: average rate from table A  (/exchangerates/rates/a/{code}/{from}/{to}/)
- gold: price of 1 g of 1000 fineness gold in PLN (/cenyzlota/{from}/{to}/), available since 2013-01-02
"""

from __future__ import annotations

import datetime as dt
import logging
import threading
from bisect import bisect_right
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config
from .domain import BASE_CURRENCY, GOLD
from .models import Rate, RateSync, utcnow

log = logging.getLogger(__name__)

EARLIEST = {GOLD: dt.date(2013, 1, 2)}
DEFAULT_EARLIEST = dt.date(2002, 1, 2)
CHUNK_DAYS = {GOLD: 360}  # NBP: max 367 days for gold, 93 days for currencies
DEFAULT_CHUNK_DAYS = 90
RETRY_AFTER = dt.timedelta(minutes=30)
ONE_DAY = dt.timedelta(days=1)

_lock = threading.Lock()
_failed_at: dict[str, dt.datetime] = {}  # last failed attempt (when NBP is unreachable)


def _fetch(code: str, start: dt.date, end: dt.date) -> list[tuple[dt.date, Decimal]]:
    if code == GOLD:
        url = f"{config.NBP_API_URL}/cenyzlota/{start}/{end}/"
    else:
        url = f"{config.NBP_API_URL}/exchangerates/rates/a/{code.lower()}/{start}/{end}/"
    resp = httpx.get(url, params={"format": "json"}, headers={"Accept": "application/json"}, timeout=8)
    if resp.status_code == 404:  # no quotes in the range (e.g. a weekend only)
        return []
    resp.raise_for_status()
    data = resp.json()
    if code == GOLD:
        return [(dt.date.fromisoformat(r["data"]), Decimal(str(r["cena"]))) for r in data]
    return [(dt.date.fromisoformat(r["effectiveDate"]), Decimal(str(r["mid"]))) for r in data["rates"]]


def _fetch_range(code: str, start: dt.date, end: dt.date) -> list[tuple[dt.date, Decimal]]:
    step = dt.timedelta(days=CHUNK_DAYS.get(code, DEFAULT_CHUNK_DAYS))
    out: list[tuple[dt.date, Decimal]] = []
    cur = start
    while cur <= end:
        chunk_end = min(cur + step, end)
        out.extend(_fetch(code, cur, chunk_end))
        cur = chunk_end + ONE_DAY
    return out


def ensure_rates(db: Session, code: str, start: dt.date, end: dt.date | None = None) -> None:
    """Fetch missing NBP quotes for [start, end]. Network errors are only logged."""
    if code == BASE_CURRENCY:
        return
    today = dt.date.today()
    end = min(end or today, today)
    start = min(max(start, EARLIEST.get(code, DEFAULT_EARLIEST)), end)

    with _lock:
        sync = db.get(RateSync, code)
        now = utcnow()
        ranges: list[tuple[dt.date, dt.date]] = []
        if sync is None:
            ranges.append((start, end))
        else:
            if start < sync.from_date:
                ranges.append((start, sync.from_date - ONE_DAY))
            if end > sync.to_date:
                tail_only = not ranges
                recently = sync.last_attempt_at and now - sync.last_attempt_at < RETRY_AFTER
                if not (tail_only and recently):
                    ranges.append((sync.to_date + ONE_DAY, end))
        if not ranges:
            return
        failed = _failed_at.get(code)
        if failed and now - failed < RETRY_AFTER:
            return

        try:
            fetched = [row for a, b in ranges for row in _fetch_range(code, a, b)]
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            log.warning("Nie udało się pobrać kursów %s z NBP: %s", code, exc)
            _failed_at[code] = now
            if sync is not None:
                sync.last_attempt_at = now
                db.commit()
            return

        _failed_at.pop(code, None)
        if fetched:
            lo, hi = min(d for d, _ in fetched), max(d for d, _ in fetched)
            existing = set(
                db.scalars(
                    select(Rate.date).where(Rate.code == code, Rate.date >= lo, Rate.date <= hi)
                )
            )
            for d, value in fetched:
                if d not in existing:
                    db.add(Rate(code=code, date=d, value=value))
                    existing.add(d)

        # NBP publishes today's quote during the day, so "today" is left open to be checked again.
        covered_to = end if end < today else today - ONE_DAY
        if sync is None:
            db.add(RateSync(code=code, from_date=start, to_date=max(covered_to, start), last_attempt_at=now))
        else:
            sync.from_date = min(sync.from_date, start)
            sync.to_date = max(sync.to_date, covered_to)
            sync.last_attempt_at = now
        db.commit()


class RateBook:
    """Rates loaded into memory; the rate for a day = the last quote not later than that day."""

    def __init__(self, db: Session, codes, start: dt.date, end: dt.date | None = None, fetch: bool = True):
        self._data: dict[str, tuple[list[dt.date], list[Decimal]]] = {}
        for code in sorted(set(codes) - {BASE_CURRENCY}):
            if fetch:
                ensure_rates(db, code, start - dt.timedelta(days=10), end)
            rows = db.execute(select(Rate.date, Rate.value).where(Rate.code == code).order_by(Rate.date)).all()
            self._data[code] = ([r[0] for r in rows], [Decimal(r[1]) for r in rows])

    def rate(self, code: str, d: dt.date) -> Decimal | None:
        if code == BASE_CURRENCY:
            return Decimal(1)
        dates, values = self._data.get(code, ([], []))
        if not dates:
            return None
        i = bisect_right(dates, d)
        # Before the first quote, use the earliest one available.
        return values[i - 1] if i else values[0]

    def latest(self, code: str) -> tuple[dt.date, Decimal] | None:
        if code == BASE_CURRENCY:
            return None
        dates, values = self._data.get(code, ([], []))
        return (dates[-1], values[-1]) if dates else None

    def missing(self) -> list[str]:
        return [c for c, (dates, _) in self._data.items() if not dates]
