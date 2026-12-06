"""Products and sellers, straight from the Olist dataset (real data)."""

from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Product(Base):
    __tablename__ = "products"

    # Olist ids are 32-character hex strings.
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    category: Mapped[str] = mapped_column(String(64), index=True)
    # One of fashion, electronics, beauty, home, other.
    category_group: Mapped[str] = mapped_column(String(16), index=True)
    weight_g: Mapped[int | None] = mapped_column(Integer)
    photos_qty: Mapped[int | None] = mapped_column(Integer)


class Seller(Base):
    __tablename__ = "sellers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    city: Mapped[str] = mapped_column(String(80))
    state: Mapped[str] = mapped_column(String(2))
