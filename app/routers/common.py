from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from ..models import Instrument, RecurringItem, User
from ..valuation import filter_by_owner


def active_users(db) -> list[User]:
    return list(db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.display_name)))


def load_instruments(db, owner: str = "all", include_archived: bool = True) -> list[Instrument]:
    q = select(Instrument).options(selectinload(Instrument.entries), selectinload(Instrument.owner))
    if not include_archived:
        q = q.where(Instrument.is_archived.is_(False))
    return filter_by_owner(db.scalars(q.order_by(Instrument.name)).all(), owner)


def load_recurring(db, owner: str = "all") -> list[RecurringItem]:
    items = db.scalars(select(RecurringItem).options(selectinload(RecurringItem.owner)).order_by(RecurringItem.name)).all()
    return filter_by_owner(items, owner)


def owner_options(db) -> list[tuple[str, str]]:
    return [("all", "Wszyscy"), *((str(u.id), u.display_name) for u in active_users(db)), ("shared", "Wspólne")]


def owner_label(inst_or_item) -> str:
    return inst_or_item.owner.display_name if inst_or_item.owner else "Wspólne"
