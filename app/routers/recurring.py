from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request

from .. import budget, domain
from ..models import RecurringAmountChange, RecurringItem
from ..rates import RateBook
from ..security import DB, CurrentUser, csrf_protect
from ..utils import parse_date, parse_decimal, today
from ..valuation import ZERO, build_portfolio, totals_at
from ..web import flash, redirect, render
from .common import active_users, load_instruments, load_recurring, owner_label, owner_options

router = APIRouter(prefix="/wydatki-okresowe")


@router.get("")
def overview(request: Request, user: CurrentUser, db: DB, owner: str = "all"):
    d = today()
    items = load_recurring(db, owner)
    book = RateBook(db, {i.currency for i in items}, d, d)
    views = budget.item_views(items, book, d)
    current = [v for v in views if budget.is_current(v.item, d)]
    inactive = [v for v in views if not budget.is_current(v.item, d)]

    def total(direction):
        return sum((v.monthly_pln for v in current if v.item.direction == direction and v.monthly_pln), ZERO)

    expenses, income = total("expense"), total("income")
    plan = budget.monthly_plan(current, d)

    by_category: dict[str, object] = {}
    for v in current:
        if v.item.direction == "expense" and v.monthly_pln:
            key = v.item.category or "Inne"
            by_category[key] = by_category.get(key, ZERO) + v.monthly_pln
    categories = sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)

    pf = build_portfolio(db, load_instruments(db, owner), d)
    liquid = totals_at(pf.histories, d).liquid
    cushion = liquid / expenses if expenses > 0 else None

    chart = {
        "labels": [p["month"].isoformat() for p in plan],
        "expenses": [float(p["expenses"]) for p in plan],
        "income": [float(p["income"]) for p in plan],
        "reserve": float(expenses),
    }
    expense_views = sorted((v for v in current if v.item.direction == "expense"),
                           key=lambda v: v.monthly_pln or ZERO, reverse=True)
    income_views = [v for v in current if v.item.direction == "income"]
    return render(
        request, "recurring.html", user=user, owner=owner, owners=owner_options(db),
        expense_views=expense_views, income_views=income_views, inactive=inactive,
        expenses=expenses, income=income, surplus=income - expenses, plan=plan, chart=chart,
        categories=categories, liquid=liquid, cushion=cushion, owner_label=owner_label,
        annual_expenses=expenses * 12,
    )


def _apply(item: RecurringItem, form) -> None:
    name = (form.get("name") or "").strip()
    if not name:
        raise ValueError("Podaj nazwę.")
    item.name = name[:120]
    item.direction = "income" if form.get("direction") == "income" else "expense"
    amount = parse_decimal(form.get("amount"), required=True)
    if amount <= 0:
        raise ValueError("Kwota musi być dodatnia.")
    item.amount = amount
    cur = form.get("currency") or "PLN"
    if cur not in domain.CURRENCIES:
        raise ValueError("Nieobsługiwana waluta.")
    item.currency = cur
    freq = form.get("frequency") or "monthly"
    if freq not in domain.FREQUENCIES:
        raise ValueError("Nieznana częstotliwość.")
    item.frequency = freq
    item.start_date = parse_date(form.get("start_date"), field="termin płatności")
    item.end_date = parse_date(form.get("end_date"), required=False, field="data zakończenia")
    if item.end_date and item.end_date < item.start_date:
        raise ValueError("Data zakończenia nie może być wcześniejsza niż pierwszy termin.")
    item.category = (form.get("category") or "").strip()[:64] or None
    owner = form.get("owner_id") or ""
    item.owner_id = int(owner) if owner.isdigit() else None
    item.notes = (form.get("notes") or "").strip() or None
    item.is_active = form.get("is_active") is not None


def _form(request, user, db, item, creating, form=None, status_code=200):
    return render(request, "recurring_form.html", user=user, item=item, creating=creating,
                  users=active_users(db), form=form or {}, status_code=status_code)


@router.get("/nowy")
def new_form(request: Request, user: CurrentUser, db: DB, kierunek: str = "expense"):
    item = RecurringItem(direction="income" if kierunek == "income" else "expense",
                         currency="PLN", frequency="monthly", start_date=today(), is_active=True)
    return _form(request, user, db, item, True)


@router.post("/nowy", dependencies=[Depends(csrf_protect)])
async def create(request: Request, user: CurrentUser, db: DB):
    form = await request.form()
    item = RecurringItem()
    try:
        _apply(item, form)
    except ValueError as exc:
        flash(request, str(exc), "error")
        return _form(request, user, db, item, True, form, 422)
    db.add(item)
    db.commit()
    flash(request, f"Dodano „{item.name}”.")
    return redirect("/wydatki-okresowe")


def _get(db, item_id: int) -> RecurringItem:
    item = db.get(RecurringItem, item_id)
    if not item:
        raise HTTPException(404, "Nie ma takiej pozycji.")
    return item


@router.get("/{item_id}/edytuj")
def edit_form(request: Request, item_id: int, user: CurrentUser, db: DB):
    return _form(request, user, db, _get(db, item_id), False)


@router.post("/{item_id}/edytuj", dependencies=[Depends(csrf_protect)])
async def edit(request: Request, item_id: int, user: CurrentUser, db: DB):
    form = await request.form()
    item = _get(db, item_id)
    try:
        _apply(item, form)
    except ValueError as exc:
        db.rollback()
        flash(request, str(exc), "error")
        return redirect(f"/wydatki-okresowe/{item_id}/edytuj")
    db.commit()
    flash(request, "Zapisano zmiany.")
    return redirect("/wydatki-okresowe")


@router.post("/{item_id}/zmiana-kwoty", dependencies=[Depends(csrf_protect)])
async def add_amount_change(request: Request, item_id: int, user: CurrentUser, db: DB):
    form = await request.form()
    item = _get(db, item_id)
    back = f"/wydatki-okresowe/{item_id}/edytuj#zmiany-kwoty"
    try:
        valid_from = parse_date(form.get("valid_from"), field="data obowiązywania")
        amount = parse_decimal(form.get("amount"), required=True)
        if amount <= 0:
            raise ValueError("Kwota musi być dodatnia.")
        if valid_from <= item.start_date:
            raise ValueError("Zmiana musi obowiązywać po pierwszym terminie. "
                             "Kwotę od pierwszego terminu zmień w polu „Kwota jednej płatności”.")
    except ValueError as exc:
        flash(request, str(exc), "error")
        return redirect(back)
    note = (form.get("note") or "").strip()[:255] or None
    existing = next((c for c in item.amount_changes if c.valid_from == valid_from), None)
    if existing:
        existing.amount, existing.note = amount, note
    else:
        item.amount_changes.append(RecurringAmountChange(valid_from=valid_from, amount=amount, note=note))
    db.commit()
    flash(request, "Zapisano zmianę kwoty.")
    return redirect(back)


@router.post("/{item_id}/zmiana-kwoty/{change_id}/usun", dependencies=[Depends(csrf_protect)])
def delete_amount_change(request: Request, item_id: int, change_id: int, user: CurrentUser, db: DB):
    change = db.get(RecurringAmountChange, change_id)
    if not change or change.item_id != item_id:
        raise HTTPException(404, "Nie ma takiej zmiany kwoty.")
    db.delete(change)
    db.commit()
    flash(request, "Usunięto zmianę kwoty.")
    return redirect(f"/wydatki-okresowe/{item_id}/edytuj#zmiany-kwoty")


@router.post("/{item_id}/usun", dependencies=[Depends(csrf_protect)])
def delete(request: Request, item_id: int, user: CurrentUser, db: DB):
    item = _get(db, item_id)
    db.delete(item)
    db.commit()
    flash(request, f"Usunięto „{item.name}”.")
    return redirect("/wydatki-okresowe")
