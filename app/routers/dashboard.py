import datetime as dt
import json
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request

from .. import budget, domain
from ..rates import RateBook
from ..security import DB, CurrentUser, csrf_protect
from ..utils import add_months
from ..valuation import ZERO, build_portfolio, net_worth_series, series_dates, totals_at
from ..web import flash, redirect, render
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


def default_excluded(user) -> set[int]:
    try:
        return {int(x) for x in json.loads(user.dashboard_excluded or "[]")}
    except (ValueError, TypeError):
        return set()


def resolve_selection(available, user, f: int, i: list[int] | None, wszystkie: int) -> tuple[set[int], bool]:
    """Wybrane instrumenty: jawny wybór z formularza (f=1), "wszystkie" albo domyślne ustawienie użytkownika.
    Zwraca (id wybranych, czy wybór pochodzi z URL – trzeba go przenosić w linkach)."""
    ids = {x.id for x in available}
    if wszystkie:
        return ids, True
    if f:
        return ids & set(i or []), True
    return ids - default_excluded(user), False


@router.get("/")
def dashboard(
    request: Request, user: CurrentUser, db: DB, owner: str = "all", zakres: str = "all",
    f: int = 0, i: Annotated[list[int] | None, Query()] = None, wszystkie: int = 0,
):
    available = load_instruments(db, owner)
    selected, explicit = resolve_selection(available, user, f, i, wszystkie)
    instruments = [x for x in available if x.id in selected]
    # parametry wyboru doklejane do linków (zakładki osób i zakresu), by filtr nie znikał
    sel_qs = ""
    if explicit:
        sel_qs = "&wszystkie=1" if wszystkie else "&" + urlencode([("f", 1), *(("i", x) for x in sorted(selected))])
    has_default = bool(default_excluded(user))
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
        has_instruments=bool(available), available=available, selected=selected, sel_qs=sel_qs,
        has_default=has_default, filtered=len(selected) < len(available),
    )


@router.post("/podsumowanie/domyslne", dependencies=[Depends(csrf_protect)])
async def save_default(request: Request, user: CurrentUser, db: DB):
    form = await request.form()
    owner = form.get("owner") or "all"
    if owner not in ("all", "shared") and not owner.isdigit():
        owner = "all"
    if form.get("reset"):
        user.dashboard_excluded = None
        db.commit()
        flash(request, "Przywrócono domyślny widok: wszystkie instrumenty.")
        return redirect(f"/?owner={owner}")
    shown = {x.id for x in load_instruments(db, owner)}
    chosen = {int(v) for v in form.getlist("i") if str(v).isdigit()}
    # instrumenty spoza bieżącego widoku (inny właściciel) zachowują dotychczasowe ustawienie
    excluded = (default_excluded(user) - shown) | (shown - chosen)
    user.dashboard_excluded = json.dumps(sorted(excluded)) if excluded else None
    db.commit()
    flash(request, "Zapisano domyślny wybór instrumentów w podsumowaniu.")
    return redirect(f"/?owner={owner}")


@router.get("/slowniczek")
def glossary(request: Request, user: CurrentUser):
    return render(request, "glossary.html", user=user)
