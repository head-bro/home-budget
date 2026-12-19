from __future__ import annotations

import datetime as dt
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from .. import domain
from ..forecast import amortization, linear_trend
from ..models import Entry, Instrument, utcnow
from ..security import DB, CurrentUser, csrf_protect
from ..utils import parse_date, parse_decimal, today
from ..valuation import ZERO, build_portfolio, instrument_series
from ..web import flash, redirect, render
from .common import active_users, load_instruments, owner_label

router = APIRouter(prefix="/instrumenty")

FORECAST_MONTHS = 12


def _get(db, inst_id: int) -> Instrument:
    inst = db.scalar(
        select(Instrument)
        .where(Instrument.id == inst_id)
        .options(selectinload(Instrument.entries).selectinload(Entry.created_by), selectinload(Instrument.owner))
    )
    if not inst:
        raise HTTPException(404, "Nie ma takiego instrumentu.")
    return inst


def _collateral_options(db, exclude_id: int | None = None):
    rows = db.scalars(select(Instrument).where(Instrument.kind.in_(["real_estate", "other_asset"]))).all()
    return [i for i in rows if i.id != exclude_id]


def _fine_grams(form, prefix: str = "") -> Decimal | None:
    """Masa czystego złota w gramach z pól: masa, jednostka (g/oz), próba (‰)."""
    mass = parse_decimal(form.get(f"{prefix}mass"), field="masa")
    if mass is None:
        return None
    if mass <= 0:
        raise ValueError("Masa musi być większa od zera.")
    if form.get(f"{prefix}mass_unit") == "oz":
        mass *= domain.TROY_OUNCE_G
    purity = parse_decimal(form.get(f"{prefix}purity"), field="próba") or Decimal(1000)
    if not (0 < purity <= 1000):
        raise ValueError("Próba musi mieścić się w zakresie 1–1000 ‰ (np. 999,9 albo 585).")
    return mass * purity / Decimal(1000)


def _apply_instrument_form(inst: Instrument, form, db, creating: bool) -> None:
    name = (form.get("name") or "").strip()
    if not name:
        raise ValueError("Podaj nazwę instrumentu.")
    kind_code = form.get("kind") or inst.kind
    if kind_code not in domain.KINDS:
        raise ValueError("Nieznany rodzaj instrumentu.")
    if not creating and domain.kind(kind_code).metal != inst.is_metal:
        raise ValueError("Nie można zmienić rodzaju między kruszcem a innym instrumentem – załóż nowy instrument.")
    k = domain.kind(kind_code)
    inst.name = name[:120]
    inst.kind = kind_code
    if k.metal:
        inst.currency, inst.metal = "PLN", domain.GOLD
    elif creating or not inst.active_entries:
        cur = form.get("currency") or "PLN"
        if cur not in domain.CURRENCIES:
            raise ValueError("Nieobsługiwana waluta.")
        inst.currency = cur
    inst.institution = (form.get("institution") or "").strip()[:120] or None
    owner = form.get("owner_id") or ""
    inst.owner_id = int(owner) if owner.isdigit() else None
    inst.interest_rate = parse_decimal(form.get("interest_rate"), field="oprocentowanie") if k.has_rate else None
    inst.monthly_payment = parse_decimal(form.get("monthly_payment"), field="rata") if k.liability else None
    linked = form.get("linked_instrument_id") or ""
    inst.linked_instrument_id = int(linked) if (k.liability and linked.isdigit()) else None
    inst.notes = (form.get("notes") or "").strip() or None


@router.get("")
def list_instruments(request: Request, user: CurrentUser, db: DB, archiwalne: int = 0):
    instruments = load_instruments(db, "all", include_archived=bool(archiwalne))
    pf = build_portfolio(db, instruments)
    groups = []
    for group in domain.GROUPS:
        snaps = [s for s in pf.snapshots if s.inst.kind_info.group == group]
        if snaps:
            groups.append((group, snaps))
    archived_count = db.scalar(select(Instrument.id).where(Instrument.is_archived.is_(True)).limit(1))
    return render(request, "instruments.html", user=user, groups=groups, archiwalne=archiwalne,
                  has_archived=archived_count is not None, owner_label=owner_label)


@router.get("/nowy")
def new_form(request: Request, user: CurrentUser, db: DB, rodzaj: str = "savings"):
    inst = Instrument(kind=rodzaj if rodzaj in domain.KINDS else "savings", currency="PLN", owner_id=None)
    return render(request, "instrument_form.html", user=user, inst=inst, creating=True,
                  users=active_users(db), collaterals=_collateral_options(db), form={})


@router.post("/nowy", dependencies=[Depends(csrf_protect)])
async def create(request: Request, user: CurrentUser, db: DB):
    form = await request.form()
    inst = Instrument(created_by_id=user.id)
    try:
        _apply_instrument_form(inst, form, db, creating=True)
        start_date = parse_date(form.get("initial_date"), field="data salda początkowego")
        entry = None
        if inst.is_metal:
            grams = _fine_grams(form)
            if grams is not None:
                cost = parse_decimal(form.get("initial_cost"), field="cena zakupu")
                entry = Entry(date=start_date, type="deposit", quantity=grams, amount=cost,
                              note="Stan początkowy", created_by_id=user.id)
        else:
            amount = parse_decimal(form.get("initial_amount"), field="saldo początkowe")
            if amount is not None:
                entry = Entry(date=start_date, type="valuation", amount=amount,
                              note="Saldo początkowe", created_by_id=user.id)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return render(request, "instrument_form.html", user=user, inst=inst, creating=True,
                      users=active_users(db), collaterals=_collateral_options(db), form=form, status_code=422)
    if entry:
        inst.entries.append(entry)
    db.add(inst)
    db.commit()
    flash(request, f"Dodano instrument „{inst.name}”.")
    return redirect(f"/instrumenty/{inst.id}")


@router.get("/{inst_id}")
def detail(request: Request, inst_id: int, user: CurrentUser, db: DB):
    inst = _get(db, inst_id)
    d = today()
    pf = build_portfolio(db, [inst], d)
    h, snap = pf.histories[0], pf.snapshots[0]
    series = instrument_series(h, d)

    forecast = schedule = None
    if inst.is_liability and inst.monthly_payment and snap.balance > 0:
        schedule = amortization(float(snap.balance), float(inst.interest_rate or 0), float(inst.monthly_payment), d)
    if not schedule or "error" in schedule:
        pts = [(p.date, h.value_pln(p.date)) for p in h.points]
        if h.points and d > h.last_date:
            pts.append((d, snap.value_pln))
        forecast = linear_trend([(x, float(v)) for x, v in pts if v is not None], FORECAST_MONTHS)

    # powiązanie kredyt ↔ zabezpieczenie (nieruchomość): kapitał własny i LTV
    link = None
    if inst.is_liability and inst.linked_instrument_id:
        coll = _get(db, inst.linked_instrument_id)
        link = {"collateral": coll, "loans": [inst]}
    elif not inst.is_liability:
        loans = db.scalars(select(Instrument).where(Instrument.linked_instrument_id == inst.id)).all()
        if loans:
            link = {"collateral": inst, "loans": [_get(db, loan.id) for loan in loans]}
    if link:
        lp = build_portfolio(db, [link["collateral"], *link["loans"]], d)
        coll_value = lp.snapshots[0].value_pln or ZERO
        debt = sum((s.value_pln or ZERO for s in lp.snapshots[1:]), ZERO)
        link.update(value=coll_value, debt=debt, equity=coll_value - debt,
                    ltv=(debt / coll_value) if coll_value > 0 else None)

    labels = domain.entry_labels(inst.kind_info)
    entries = sorted(h.entries, key=lambda e: (e.date, e.id), reverse=True)
    return render(
        request, "instrument_detail.html", user=user, inst=inst, snap=snap, series=series,
        forecast=forecast, schedule=schedule, link=link, labels=labels, entries=entries,
        rate=pf.book.latest(inst.rate_code), owner_label=owner_label, horizon=FORECAST_MONTHS,
    )


@router.get("/{inst_id}/edytuj")
def edit_form(request: Request, inst_id: int, user: CurrentUser, db: DB):
    inst = _get(db, inst_id)
    return render(request, "instrument_form.html", user=user, inst=inst, creating=False,
                  users=active_users(db), collaterals=_collateral_options(db, inst.id), form={})


@router.post("/{inst_id}/edytuj", dependencies=[Depends(csrf_protect)])
async def edit(request: Request, inst_id: int, user: CurrentUser, db: DB):
    form = await request.form()
    inst = _get(db, inst_id)
    try:
        _apply_instrument_form(inst, form, db, creating=False)
    except ValueError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/instrumenty/{inst_id}/edytuj")
    db.commit()
    flash(request, "Zapisano zmiany.")
    return redirect(f"/instrumenty/{inst_id}")


@router.post("/{inst_id}/archiwizuj", dependencies=[Depends(csrf_protect)])
def toggle_archive(request: Request, inst_id: int, user: CurrentUser, db: DB):
    inst = _get(db, inst_id)
    inst.is_archived = not inst.is_archived
    db.commit()
    flash(request, "Instrument przeniesiony do archiwum." if inst.is_archived else "Instrument przywrócony z archiwum.")
    return redirect(f"/instrumenty/{inst_id}")


@router.post("/{inst_id}/usun", dependencies=[Depends(csrf_protect)])
async def delete(request: Request, inst_id: int, user: CurrentUser, db: DB):
    form = await request.form()
    inst = _get(db, inst_id)
    if (form.get("confirm_name") or "").strip() != inst.name:
        flash(request, "Aby usunąć instrument, przepisz dokładnie jego nazwę.", "error")
        return redirect(f"/instrumenty/{inst_id}/edytuj")
    name = inst.name
    db.delete(inst)
    db.commit()
    flash(request, f"Usunięto instrument „{name}” wraz z historią.")
    return redirect("/instrumenty")


@router.post("/{inst_id}/wpisy", dependencies=[Depends(csrf_protect)])
async def add_entry(request: Request, inst_id: int, user: CurrentUser, db: DB):
    form = await request.form()
    inst = _get(db, inst_id)
    try:
        etype = form.get("type") or ""
        if etype not in domain.ENTRY_TYPES:
            raise ValueError("Wybierz rodzaj operacji.")
        date = parse_date(form.get("date"))
        if date > today():
            raise ValueError("Data operacji nie może być z przyszłości.")
        entry = Entry(instrument_id=inst.id, date=date, type=etype, created_by_id=user.id,
                      note=(form.get("note") or "").strip()[:255] or None)
        if inst.is_metal:
            grams = _fine_grams(form)
            if grams is None:
                raise ValueError("Podaj masę.")
            entry.quantity = grams
            entry.amount = parse_decimal(form.get("amount"), field="kwota")
        else:
            amount = parse_decimal(form.get("amount"), required=True)
            if etype != "valuation" and amount <= 0:
                raise ValueError("Kwota wpłaty/wypłaty musi być dodatnia – kierunek wynika z rodzaju operacji.")
            entry.amount = amount
    except ValueError as exc:
        flash(request, str(exc), "error")
        return redirect(f"/instrumenty/{inst_id}#nowy-wpis")
    db.add(entry)
    db.commit()
    flash(request, "Zapisano operację.")
    return redirect(f"/instrumenty/{inst_id}")


@router.post("/{inst_id}/wpisy/{entry_id}/usun", dependencies=[Depends(csrf_protect)])
def delete_entry(request: Request, inst_id: int, entry_id: int, user: CurrentUser, db: DB):
    entry = db.get(Entry, entry_id)
    if not entry or entry.instrument_id != inst_id or entry.deleted_at:
        raise HTTPException(404, "Nie ma takiego wpisu.")
    entry.deleted_at = utcnow()
    db.commit()
    flash(request, "Wpis usunięty.")
    return redirect(f"/instrumenty/{inst_id}")
