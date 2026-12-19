"""Prosta prognoza: trend liniowy (metoda najmniejszych kwadratów) i harmonogram spłaty kredytu."""

from __future__ import annotations

import datetime as dt
import math

from .utils import add_months

DAYS_PER_MONTH = 365.25 / 12
Z95 = 1.96


def linear_trend(points: list[tuple[dt.date, float]], horizon_months: int, window_months: int | None = None) -> dict | None:
    """Trend z wpisów historycznych, zakotwiczony w ostatniej znanej wartości.

    Zwraca średnie tempo zmian (miesięcznie/rocznie), R² oraz punkty prognozy z orientacyjnym
    95% przedziałem predykcji (dostępnym od 3 punktów).
    """
    by_date: dict[dt.date, float] = {}
    for d, v in sorted(points):
        if v is not None:
            by_date[d] = float(v)
    pts = sorted(by_date.items())
    if window_months and pts:
        cutoff = pts[-1][0] - dt.timedelta(days=window_months * DAYS_PER_MONTH)
        pts = [p for p in pts if p[0] >= cutoff]
    n = len(pts)
    if n < 2:
        return None
    t0 = pts[0][0]
    xs = [(d - t0).days for d, _ in pts]
    ys = [v for _, v in pts]
    if xs[-1] - xs[0] < 7:  # za krótki okres, żeby mówić o trendzie
        return None
    xm, ym = sum(xs) / n, sum(ys) / n
    sxx = sum((x - xm) ** 2 for x in xs)
    sxy = sum((x - xm) * (y - ym) for x, y in zip(xs, ys))
    slope = sxy / sxx
    intercept = ym - slope * xm
    sse = sum((y - (intercept + slope * x)) ** 2 for x, y in zip(xs, ys))
    sst = sum((y - ym) ** 2 for y in ys)
    s = math.sqrt(sse / (n - 2)) if n > 2 else None
    r2 = (1 - sse / sst) if sst > 0 else None

    last_d, last_y = pts[-1]
    x_last = xs[-1]
    forecast = []
    for m in range(1, horizon_months + 1):
        d = add_months(last_d, m)
        x0 = (d - t0).days
        y = last_y + slope * (x0 - x_last)
        lo = hi = None
        if s is not None:
            half = Z95 * s * math.sqrt(1 + 1 / n + (x0 - xm) ** 2 / sxx)
            lo, hi = y - half, y + half
        forecast.append({"date": d.isoformat(), "value": y, "lo": lo, "hi": hi})
    return {
        "n": n,
        "from": pts[0][0],
        "to": last_d,
        "slope_month": slope * DAYS_PER_MONTH,
        "slope_year": slope * 365.25,
        "r2": r2,
        "points": forecast,
        "end_value": forecast[-1]["value"],
        "end_lo": forecast[-1]["lo"],
        "end_hi": forecast[-1]["hi"],
    }


def amortization(balance: float, annual_rate_pct: float, payment: float, start: dt.date, max_months: int = 600) -> dict | None:
    """Harmonogram rat równych: saldo zadłużenia miesiąc po miesiącu aż do spłaty."""
    if balance <= 0 or payment <= 0:
        return None
    r = annual_rate_pct / 100 / 12
    if r > 0 and payment <= balance * r:
        return {"error": "Rata nie pokrywa bieżących odsetek – przy tej racie zadłużenie nie maleje."}
    bal, interest_total, points = balance, 0.0, []
    for m in range(1, max_months + 1):
        interest = bal * r
        interest_total += interest
        bal = bal + interest - payment
        d = add_months(start, m)
        if bal <= 0.005:
            points.append({"date": d.isoformat(), "value": 0.0})
            return {"points": points, "payoff_date": d, "months": m, "interest_total": interest_total}
        points.append({"date": d.isoformat(), "value": bal})
    return {"points": points, "payoff_date": None, "months": max_months, "interest_total": interest_total}


def value_at_horizon(points: list[dict], target: dt.date) -> float | None:
    last = None
    for p in points:
        if dt.date.fromisoformat(p["date"]) > target:
            break
        last = p["value"]
    return last
