"""Import every model here so Alembic's autogenerate can see them all."""

from app.models.catalog import Product, Seller
from app.models.customer import Customer
from app.models.order import Order, OrderItem
from app.models.returns import Return, SimCustomerPersona, SimReturnLabel

__all__ = [
    "Customer",
    "Order",
    "OrderItem",
    "Product",
    "Return",
    "Seller",
    "SimCustomerPersona",
    "SimReturnLabel",
]
