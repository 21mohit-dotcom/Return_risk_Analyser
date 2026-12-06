"""Returns (simulated) and their fraud labels.

`returns` holds only what a real shop would know about a return request.
The ground truth the simulator planted lives in separate `sim_*` tables, so it is
always obvious which columns are simulated labels and they never leak into features
by accident.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Numeric, SmallInteger, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Return(Base):
    __tablename__ = "returns"
    __table_args__ = (
        # Every history feature filters "this customer's returns before time T".
        Index("ix_returns_customer_requested", "customer_id", "requested_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    order_item_id: Mapped[int] = mapped_column(ForeignKey("order_items.id"), unique=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    requested_at: Mapped[datetime] = mapped_column(DateTime)
    days_to_return: Mapped[int] = mapped_column(SmallInteger)
    # size_issue, defective, not_as_described, changed_mind or wrong_item
    reason: Mapped[str] = mapped_column(String(20))
    reason_text: Mapped[str] = mapped_column(Text)
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    # ok, damaged, used, mismatch or not_received. Known only once inspected_at has passed.
    # Empty for a return the API has just received: the item is not back yet.
    inspection_result: Mapped[str | None] = mapped_column(String(16))
    inspected_at: Mapped[datetime | None] = mapped_column(DateTime)
    # Where the return is in its life: closed (historical, fully processed), approved
    # (refunded at once), awaiting_inspection, on_hold (in the review queue), or
    # rejected (an analyst confirmed fraud). See app/services/scoring.py.
    status: Mapped[str] = mapped_column(String(24), server_default="closed")


class SimReturnLabel(Base):
    """SIMULATED ground truth for each return. Training labels only: never a feature."""

    __tablename__ = "sim_return_labels"

    return_id: Mapped[int] = mapped_column(ForeignKey("returns.id"), primary_key=True)
    is_fraud: Mapped[bool] = mapped_column(Boolean)
    # none, wardrobing, item_swap or refund_not_returned (before label noise)
    fraud_pattern: Mapped[str] = mapped_column(String(24))


class SimCustomerPersona(Base):
    """SIMULATED hidden persona of each customer. For analysis only: never a feature."""

    __tablename__ = "sim_customer_personas"

    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), primary_key=True)
    persona: Mapped[str] = mapped_column(String(24))
