import datetime as dt

from fastapi import APIRouter, Request

from .. import budget, domain
from ..rates import RateBook
from ..security import DB, CurrentUser
from ..utils import add_months
from ..valuation import ZERO, build_portfolio, net_worth_series, series_dates, totals_at
from ..web import render
from .common import load_instruments, load_recurring, owner_label, owner_options

router = APIRouter()

RANGES = {"1y": ("12 miesięcy", 12), "3y": ("3 lata", 36), "5y": ("5 lat", 60), "all": ("Całość", None)}


def recurring_monthly(db, owner: str, today: dt.date):
    items = [i for i in load_recurring(db, owner) if budget.is_current(i, today)]
    if not items:
        return None
    book = RateBook(db, {i.currency for i in items}, today, today)
    views = budget.item_views(items, book, today)
    exp = sum((v.monthly_pln for v in views if v.item.direction == "expense" and v.monthly_pln), ZERO)
    inc = sum((v.monthly_pln for v in views if v.item.direction == "income" and v.monthly_pln), ZERO)
    return {"expenses": exp, "income": inc, "surplus": inc - exp}


@router.get("/")
def dashboard(request: Request, user: CurrentUser, db: DB, owner: str = "all", zakres: str = "all"):
    instruments = load_instruments(db, owner)
    pf = build_portfolio(db, instruments)
    today = pf.today
    now = totals_at(pf.histories, today)

    changes = []
    if pf.start:
        for label, d in [
            ("30 dni", today - dt.timedelta(days=30)),
            ("od początku roku", dt.date(today.year, 1, 1)),
            ("12 miesięcy", add_months(today, -12)),
        ]:
            if d < pf.start:
                continue
            prev = totals_at(pf.histories, d).net
            diff = now.net - prev
            changes.append({"label": label, "diff": diff, "pct": (diff / abs(prev)) if prev else None})

    series = None
    if pf.start:
        months = RANGES.get(zakres, RANGES["all"])[1]
        start = max(pf.start, add_months(today, -months)) if months else pf.start
        series = net_worth_series(pf.histories, series_dates(pf.histories, start, today))

    groups, allocation = [], []
    for group in domain.GROUPS:
        snaps = [
            s for s in pf.snapshots
            if s.inst.kind_info.group == group and (not s.inst.is_archived or s.balance != 0)
        ]
        if not snaps:
            continue
        total = sum((s.value_pln or ZERO for s in snaps), ZERO)
        groups.append({"name": group, "snapshots": snaps, "total": total,
                       "liability": snaps[0].inst.is_liability})
        if not snaps[0].inst.is_liability and total > 0:
            allocation.append({"name": group, "value": float(total)})

    stale = [s for s in pf.snapshots if s.stale and not s.inst.is_archived]
    monthly = recurring_monthly(db, owner, today)
    cushion = (now.liquid / monthly["expenses"]) if monthly and monthly["expenses"] > 0 else None

    used_codes = sorted({i.rate_code for i in instruments if i.active_entries} - {"PLN"})
    rates = [(c, pf.book.latest(c)) for c in used_codes]

    return render(
        request, "dashboard.html", user=user,
        owner=owner, owners=owner_options(db), zakres=zakres, ranges=RANGES,
        totals=now, changes=changes, series=series, groups=groups, allocation=allocation,
        stale=stale, monthly=monthly, cushion=cushion, rates=rates, owner_label=owner_label,
        has_instruments=bool(instruments),
    )


@router.get("/slowniczek")
def glossary(request: Request, user: CurrentUser):
    return render(request, "glossary.html", user=user)
