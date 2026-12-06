"""Orders and their items: real Olist orders, owned by simulated customers."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, Numeric, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        # "All orders of this customer, newest first" is the most common history query.
        Index("ix_orders_customer_purchased", "customer_id", "purchased_at"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"))
    purchased_at: Mapped[datetime] = mapped_column(DateTime)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime)
    estimated_delivery_at: Mapped[datetime | None] = mapped_column(DateTime)
    status: Mapped[str] = mapped_column(String(16))
    is_late: Mapped[bool] = mapped_column(Boolean)
    payment_type: Mapped[str | None] = mapped_column(String(20))
    payment_installments: Mapped[int | None] = mapped_column(SmallInteger)
    # The customer's real 1 to 5 star review of this order (missing for under 1%).
    review_score: Mapped[int | None] = mapped_column(SmallInteger)


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (Index("uq_order_items_order_seq", "order_id", "seq", unique=True),)

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"))
    seq: Mapped[int] = mapped_column(Integer)  # 1, 2, 3... within the order
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"))
    seller_id: Mapped[str] = mapped_column(ForeignKey("sellers.id"))
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    freight_value: Mapped[Decimal] = mapped_column(Numeric(10, 2))
