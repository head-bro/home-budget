"""Calculation tests (no database or network). Run: pytest"""
import datetime as dt
import os
from decimal import Decimal as D
from types import SimpleNamespace as NS

os.environ.setdefault("DATA_DIR", "/tmp/home-budget-test")

from app import budget, domain, forecast, utils, valuation  # noqa: E402


class RateBook:
    def __init__(self, rates):
        self.r = rates

    def rate(self, code, d):
        return D(1) if code == "PLN" else self.r.get(code)

    def latest(self, code):
        return (dt.date(2026, 12, 18), self.r[code]) if code in self.r else None


def test_calculations():
    assert utils.parse_decimal("1 234,56") == D("1234.56")
    assert utils.parse_decimal("1.234,56") == D("1234.56")
    assert utils.parse_decimal("12.5") == D("12.5")
    assert utils.parse_decimal("") is None
    try: utils.parse_decimal("abc"); raise SystemExit("bad")
    except ValueError: pass
    assert utils.fmt_money(D("1234567.891")) == "1 234 567,89 zł", utils.fmt_money(D("1234567.891"))
    assert utils.fmt_money(D("-5")) == "−5,00 zł"
    assert utils.add_months(dt.date(2026,1,31), 1) == dt.date(2026,2,28)
    assert utils.add_months(dt.date(2026,11,15), 3) == dt.date(2027,2,15)

    def E(i, d, t, a=None, q=None):
        return NS(id=i, date=d, type=t, amount=None if a is None else D(a), quantity=None if q is None else D(q), deleted_at=None)

    def inst(kind, entries, cur="PLN", **kw):
        k = domain.kind(kind)
        obj = NS(kind=kind, kind_info=k, is_liability=k.liability, is_metal=k.metal, is_liquid=k.liquid,
                 currency=cur, rate_code=("XAU" if k.metal else cur), active_entries=entries, is_archived=False, **kw)
        return obj

    # savings: initial 10000, deposit 2000, valuation 12500 => result 500
    sav = inst("savings", [E(1, dt.date(2026,1,1), "valuation", "10000"), E(2, dt.date(2026,3,1), "deposit", "2000"), E(3, dt.date(2026,6,1), "valuation", "12500")])
    book = RateBook({"XAU": D("490"), "EUR": D("4.25")})
    h = valuation.History(sav, book)
    s = valuation.snapshot(h, dt.date(2026,12,19))
    assert s.balance == D("12500") and s.contributions == D("12000") and s.result == D("500"), s
    assert abs(s.result_pct - D("500")/D("12000")) < D("0.0001")
    assert h.balance_at(dt.date(2025,12,31)) == 0
    assert h.balance_at(dt.date(2026,3,15)) == D("12000")

    # gold: buy 1 oz fine (31.1035g) for 12000, sell 10g for 5000
    gold = inst("metal", [E(1, dt.date(2026,2,1), "deposit", "12000", "31.1034768"), E(2, dt.date(2026,8,1), "withdrawal", "5000", "10")])
    hg = valuation.History(gold, book)
    sg = valuation.snapshot(hg, dt.date(2026,12,19))
    assert sg.balance == D("21.1034768"), sg.balance
    assert sg.value_pln == D("21.1034768") * 490
    assert sg.contributions == D("7000")
    print("gold value", sg.value_pln, "result", sg.result)

    # EUR account
    eur = inst("current", [E(1, dt.date(2026,5,1), "valuation", "1000")], cur="EUR")
    he = valuation.History(eur, book)
    assert he.value_pln(dt.date(2026,12,1)) == D("4250")

    # mortgage
    mort = inst("mortgage", [E(1, dt.date(2026,1,1), "valuation", "400000"), E(2, dt.date(2026,6,1), "withdrawal", "10000")], interest_rate=D("7"), monthly_payment=D("3000"))
    hm = valuation.History(mort, book)
    t = valuation.totals_at([h, hg, he, hm], dt.date(2026,12,19))
    assert t.liabilities == D("390000")
    assert t.net == t.assets - D("390000")
    assert t.liquid == D("12500") + D("4250")
    print("totals", t.assets, t.liabilities, t.net, t.liquid)

    dates = valuation.series_dates([h, hg, he, hm], dt.date(2026,1,1), dt.date(2026,12,19))
    ser = valuation.net_worth_series([h, hg, he, hm], dates)
    assert len(ser["dates"]) == len(dates) > 50
    assert valuation.filter_by_owner([NS(owner_id=None), NS(owner_id=2)], "shared")[0].owner_id is None
    assert len(valuation.filter_by_owner([NS(owner_id=None), NS(owner_id=2)], "2")) == 1
    isr = valuation.instrument_series(hg, dt.date(2026,12,19))
    assert isr["dates"][0] == "2026-02-01"

    # forecast
    pts = [(dt.date(2026,1,1), 1000.0), (dt.date(2026,2,1), 1100.0), (dt.date(2026,3,1), 1190.0), (dt.date(2026,4,1), 1310.0)]
    tr = forecast.linear_trend(pts, 12)
    assert 95 < tr["slope_month"] < 110, tr["slope_month"]
    assert tr["points"][0]["lo"] < tr["points"][0]["value"] < tr["points"][0]["hi"]
    assert forecast.linear_trend(pts[:1], 12) is None
    tr2 = forecast.linear_trend(pts[:2], 6)
    assert tr2["points"][0]["lo"] is None
    am = forecast.amortization(390000, 7, 3000, dt.date(2026,12,19))
    print("mortgage payoff", am["payoff_date"], am["months"], round(am["interest_total"]))
    assert am["months"] > 200
    assert "error" in forecast.amortization(390000, 7, 2000, dt.date(2026,12,19))
    assert forecast.amortization(1000, 0, 100, dt.date(2026,1,1))["months"] == 10

    # budget
    oc = NS(name="OC", direction="expense", amount=D("1200"), currency="PLN", frequency="annual", start_date=dt.date(2024,3,15), end_date=None, is_active=True, amount_changes=[])
    rent = NS(name="Czynsz", direction="expense", amount=D("800"), currency="PLN", frequency="monthly", start_date=dt.date(2025,1,10), end_date=None, is_active=True, amount_changes=[])
    sal = NS(name="Pensja", direction="income", amount=D("2000"), currency="EUR", frequency="monthly", start_date=dt.date(2025,1,10), end_date=dt.date(2027,3,31), is_active=True, amount_changes=[])
    q = NS(name="Woda", direction="expense", amount=D("300"), currency="PLN", frequency="quarterly", start_date=dt.date(2026,1,31), end_date=None, is_active=True, amount_changes=[])
    today = dt.date(2026,12,19)
    assert budget.next_due(oc, today) == dt.date(2027,3,15)
    assert budget.next_due(rent, today) == dt.date(2027,1,10)
    assert budget.next_due(q, today) == dt.date(2027,1,31)
    assert list(budget.occurrences(q, dt.date(2026,1,1), dt.date(2026,12,31))) == [dt.date(2026,1,31), dt.date(2026,4,30), dt.date(2026,7,31), dt.date(2026,10,31)]
    views = budget.item_views([oc, rent, sal, q], book, today)
    assert views[0].monthly_pln == D("100")
    assert views[2].amount_pln == D("8500")
    plan = budget.monthly_plan(views, today)
    assert len(plan) == 12 and plan[0]["month"] == dt.date(2026,12,1)
    mar = plan[3]
    assert mar["month"] == dt.date(2027,3,1) and mar["expenses"] == D("2000"), mar
    assert plan[4]["income"] == 0  # salary ends in March 2027

    # amount changes over time (rent raised every 6 months) and a bimonthly bill
    rent2 = NS(name="Czynsz", direction="expense", amount=D("800"), currency="PLN", frequency="monthly",
               start_date=dt.date(2025,1,10), end_date=None, is_active=True,
               amount_changes=[NS(valid_from=dt.date(2027,7,1), amount=D("900")), NS(valid_from=dt.date(2026,7,1), amount=D("850"))])
    assert budget.amount_on(rent2, dt.date(2026,6,30)) == D("800")
    assert budget.amount_on(rent2, dt.date(2026,7,1)) == D("850")
    assert budget.amount_on(rent2, dt.date(2027,7,10)) == D("900")
    assert budget.next_change(rent2, today).valid_from == dt.date(2027,7,1)
    power = NS(name="Prąd", direction="expense", amount=D("250"), currency="PLN", frequency="bimonthly",
               start_date=dt.date(2026,11,20), end_date=None, is_active=True, amount_changes=[])
    v2 = budget.item_views([rent2, power], book, today)
    assert v2[0].amount == D("850") and v2[0].monthly_pln == D("850")
    assert v2[1].monthly_pln == D("125")
    p2 = budget.monthly_plan(v2, today)
    assert [p["month"].month for p in p2 if any(n == "Prąd" for _, n, _ in p["irregular"])] == [1, 3, 5, 7, 9, 11]
    jul = next(p for p in p2 if p["month"] == dt.date(2027,7,1))
    assert jul["expenses"] == D("900") + D("250"), jul
    jun = next(p for p in p2 if p["month"] == dt.date(2027,6,1))
    assert jun["expenses"] == D("850"), jun
    print("plan", [(p["month"].isoformat(), str(p["expenses"]), str(p["income"])) for p in plan])
