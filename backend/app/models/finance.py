from datetime import datetime
from enum import Enum as PyEnum
from typing import Any

from sqlalchemy import JSON, BigInteger, CheckConstraint, DateTime, Enum, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.time_utils import utc_now


class Account(str, PyEnum):
    psp_clearing = "psp_clearing"
    escrow_liability = "escrow_liability"
    naviboat_fee_revenue = "naviboat_fee_revenue"
    psp_fee_recovery = "psp_fee_recovery"
    psp_fee_expense = "psp_fee_expense"
    host_payable = "host_payable"
    guest_refund = "guest_refund"


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    endpoint: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[str] = mapped_column(String(64))
    status_code: Mapped[int]
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class JournalEntry(Base):
    __tablename__ = "journal_entries"

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[str] = mapped_column(ForeignKey("bookings.id"), index=True)
    event: Mapped[str] = mapped_column(String(32))
    provider_reference: Mapped[str | None] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    lines: Mapped[list["JournalLine"]] = relationship(back_populates="entry")


class JournalLine(Base):
    __tablename__ = "journal_lines"
    __table_args__ = (
        CheckConstraint(
            "debit_cents >= 0 AND credit_cents >= 0 AND (debit_cents = 0 OR credit_cents = 0)",
            name="ck_journal_line_amounts",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    journal_entry_id: Mapped[int] = mapped_column(ForeignKey("journal_entries.id"), index=True)
    account: Mapped[Account] = mapped_column(
        Enum(Account, native_enum=False, create_constraint=True)
    )
    debit_cents: Mapped[int] = mapped_column(BigInteger)
    credit_cents: Mapped[int] = mapped_column(BigInteger)
    entry: Mapped[JournalEntry] = relationship(back_populates="lines")


class CostShareItem(Base):
    __tablename__ = "cost_share_items"
    __table_args__ = (CheckConstraint("amount_cents > 0", name="ck_cost_share_item_amount"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), index=True)
    category: Mapped[str] = mapped_column(String(32))
    description: Mapped[str] = mapped_column(String(256))
    amount_cents: Mapped[int] = mapped_column(BigInteger)
    receipt: Mapped["Receipt"] = relationship(back_populates="item")


class Receipt(Base):
    __tablename__ = "receipts"

    cost_share_item_id: Mapped[int] = mapped_column(
        ForeignKey("cost_share_items.id"), primary_key=True
    )
    reference: Mapped[str] = mapped_column(String(256))
    item: Mapped[CostShareItem] = relationship(back_populates="receipt")


class Invoice(Base):
    __tablename__ = "invoices"

    booking_id: Mapped[str] = mapped_column(ForeignKey("bookings.id"), primary_key=True)
    number: Mapped[str] = mapped_column(String(64), unique=True)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    lines: Mapped[list["InvoiceLine"]] = relationship(back_populates="invoice")


class InvoiceLine(Base):
    __tablename__ = "invoice_lines"
    __table_args__ = (
        CheckConstraint(
            "gross_amount_cents >= 0 AND net_amount_cents >= 0 AND vat_amount_cents >= 0 "
            "AND gross_amount_cents = net_amount_cents + vat_amount_cents "
            "AND vat_rate_bps BETWEEN 0 AND 10000",
            name="ck_invoice_line_amounts",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    booking_id: Mapped[str] = mapped_column(ForeignKey("invoices.booking_id"), index=True)
    description: Mapped[str] = mapped_column(String(256))
    net_amount_cents: Mapped[int] = mapped_column(BigInteger)
    vat_amount_cents: Mapped[int] = mapped_column(BigInteger)
    gross_amount_cents: Mapped[int] = mapped_column(BigInteger)
    vat_rate_bps: Mapped[int]
    invoice: Mapped[Invoice] = relationship(back_populates="lines")
