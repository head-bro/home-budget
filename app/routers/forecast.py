from __future__ import annotations

from fastapi import APIRouter, Request

from ..forecast import amortization, linear_trend, value_at_horizon
from ..security import DB, CurrentUser
from ..utils import add_months, month_starts, today
from ..valuation import net_worth_series, totals_at
from ..valuation import build_portfolio
from ..web import render
from .common import load_instruments, owner_label, owner_options

router = APIRouter()

HORIZONS = {12: "1 rok", 24: "2 lata", 60: "5 lat", 120: "10 lat"}
WINDOWS = {6: "6 miesięcy", 12: "12 miesięcy", 24: "24 miesiące", 0: "cała historia"}


@router.get("/prognoza")
def forecast_view(request: Request, user: CurrentUser, db: DB, owner: str = "all",
                  horyzont: int = 24, okno: int = 12):
    horyzont = horyzont if horyzont in HORIZONS else 24
    okno = okno if okno in WINDOWS else 12
    d = today()
    instruments = load_instruments(db, owner)
    pf = build_portfolio(db, instruments, d)
    target = add_months(d, horyzont)

    history = total_trend = None
    if pf.start:
        # majątek netto próbkowany co miesiąc – każdy miesiąc ma tę samą wagę w trendzie
        dates = sorted(set(month_starts(pf.start, d)) | {pf.start, d})
        history = net_worth_series(pf.histories, dates)
        pts = list(zip(dates, history["net"]))
        total_trend = linear_trend(pts, horyzont, okno or None)

    rows = []
    for h, s in zip(pf.histories, pf.snapshots):
        if s.inst.is_archived or not h.points:
            continue
        row = {"snap": s, "trend": None, "schedule": None, "projected": None}
        inst = s.inst
        if inst.is_liability and inst.monthly_payment and s.balance > 0:
            sched = amortization(float(s.balance), float(inst.interest_rate or 0), float(inst.monthly_payment), d)
            row["schedule"] = sched
            if sched and "points" in sched:
                rate = float(pf.book.rate(inst.rate_code, d) or 1)
                v = value_at_horizon(sched["points"], target)
                row["projected"] = (v if v is not None else float(s.balance)) * rate
        if row["projected"] is None:
            pts = [(p.date, h.value_pln(p.date)) for p in h.points]
            if d > h.last_date:
                pts.append((d, s.value_pln))
            trend = linear_trend([(x, float(v)) for x, v in pts if v is not None], horyzont, okno or None)
            row["trend"] = trend
            if trend:
                row["projected"] = trend["end_value"]
        rows.append(row)

    now = totals_at(pf.histories, d)
    return render(
        request, "forecast.html", user=user, owner=owner, owners=owner_options(db),
        horyzont=horyzont, okno=okno, horizons=HORIZONS, windows=WINDOWS, target=target,
        history=history, trend=total_trend, rows=rows, totals=now, owner_label=owner_label,
    )
