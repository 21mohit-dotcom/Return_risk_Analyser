"""The first table: customers.

Phase 0 only needs one real table to prove the migration pipeline works end to
end. Orders, returns, risk_scores and the rest arrive in Phase 1 and Phase 3.
"""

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
    # "prepaid" or "cod" (cash on delivery). COD customers return more often in India.
    payment_pref: Mapped[str] = mapped_column(String(20))
