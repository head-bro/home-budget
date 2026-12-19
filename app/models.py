from __future__ import annotations

import datetime as dt
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from . import domain
from .db import Base

MONEY = Numeric(18, 4)
QUANTITY = Numeric(18, 6)


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC).replace(tzinfo=None)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
    # JSON z id instrumentów ukrytych domyślnie w podsumowaniu (nowe instrumenty są widoczne)
    dashboard_excluded: Mapped[str | None] = mapped_column(Text, nullable=True)


class Instrument(Base):
    """Instrument finansowy: rachunek, lokata, IKE, nieruchomość, kruszec, kredyt…"""

    __tablename__ = "instruments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(32))
    currency: Mapped[str] = mapped_column(String(3), default="PLN")
    metal: Mapped[str | None] = mapped_column(String(8), nullable=True)
    institution: Mapped[str | None] = mapped_column(String(120), nullable=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(8, 4), nullable=True)
    monthly_payment: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    linked_instrument_id: Mapped[int | None] = mapped_column(
        ForeignKey("instruments.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )

    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])
    linked: Mapped[Instrument | None] = relationship(
        remote_side="Instrument.id", foreign_keys=[linked_instrument_id]
    )
    entries: Mapped[list[Entry]] = relationship(
        back_populates="instrument", cascade="all, delete-orphan"
    )

    @property
    def kind_info(self) -> domain.Kind:
        return domain.kind(self.kind)

    @property
    def is_liability(self) -> bool:
        return self.kind_info.liability

    @property
    def is_metal(self) -> bool:
        return self.kind_info.metal

    @property
    def is_liquid(self) -> bool:
        return self.kind_info.liquid

    @property
    def rate_code(self) -> str:
        """Kod kursu NBP potrzebny do przeliczenia na PLN."""
        if self.is_metal:
            return self.metal or domain.GOLD
        return self.currency

    @property
    def active_entries(self) -> list[Entry]:
        return sorted((e for e in self.entries if e.deleted_at is None), key=lambda e: (e.date, e.id))


class Entry(Base):
    """Wpis w historii instrumentu.

    type:
      deposit    – przepływ zwiększający saldo (wpłata, zakup kruszcu, zwiększenie długu)
      withdrawal – przepływ zmniejszający saldo (wypłata, sprzedaż, spłata kredytu)
      valuation  – ustawienie salda na konkretną wartość (wycena / aktualizacja salda)
    amount   – kwota w walucie instrumentu (dla kruszców: cena zakupu/sprzedaży w PLN, opcjonalna)
    quantity – tylko kruszce: masa czystego kruszcu w gramach
    """

    __tablename__ = "entries"
    __table_args__ = (Index("ix_entries_instrument_date", "instrument_id", "date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    instrument_id: Mapped[int] = mapped_column(ForeignKey("instruments.id", ondelete="CASCADE"))
    date: Mapped[dt.date] = mapped_column(Date)
    type: Mapped[str] = mapped_column(String(16))
    amount: Mapped[Decimal | None] = mapped_column(MONEY, nullable=True)
    quantity: Mapped[Decimal | None] = mapped_column(QUANTITY, nullable=True)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)
    deleted_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)

    instrument: Mapped[Instrument] = relationship(back_populates="entries")
    created_by: Mapped[User | None] = relationship(foreign_keys=[created_by_id])


class RecurringItem(Base):
    """Wydatek lub dochód okresowy (stałe zobowiązanie budżetowe)."""

    __tablename__ = "recurring_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    direction: Mapped[str] = mapped_column(String(8), default="expense")  # expense | income
    amount: Mapped[Decimal] = mapped_column(MONEY)
    currency: Mapped[str] = mapped_column(String(3), default="PLN")
    frequency: Mapped[str] = mapped_column(String(16), default="monthly")
    start_date: Mapped[dt.date] = mapped_column(Date)
    end_date: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    owner_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime, default=utcnow)

    owner: Mapped[User | None] = relationship(foreign_keys=[owner_id])


class Rate(Base):
    """Kurs NBP: waluta (średni kurs, tabela A) albo cena 1 g złota (XAU) w PLN."""

    __tablename__ = "rates"
    __table_args__ = (UniqueConstraint("code", "date", name="uq_rates_code_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(8))
    date: Mapped[dt.date] = mapped_column(Date)
    value: Mapped[Decimal] = mapped_column(Numeric(18, 6))


class RateSync(Base):
    """Zakres dat, dla którego kursy danego kodu zostały już pobrane z NBP."""

    __tablename__ = "rate_sync"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    from_date: Mapped[dt.date] = mapped_column(Date)
    to_date: Mapped[dt.date] = mapped_column(Date)
    last_attempt_at: Mapped[dt.datetime | None] = mapped_column(DateTime, nullable=True)
