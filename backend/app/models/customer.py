"""Customers. In Phase 1 these are simulated: real Olist orders are re-assigned to
them so each customer has a purchase history (see ml/README.md)."""

from datetime import date

from sqlalchemy import Date, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class Customer(TimestampMixin, Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    signup_date: Mapped[date] = mapped_column(Date)
    city: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(2))
    # The payment type the customer uses most: credit_card, boleto, voucher or debit_card.
    payment_pref: Mapped[str] = mapped_column(String(20))
