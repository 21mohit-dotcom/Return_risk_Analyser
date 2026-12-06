"""Import every model here so Alembic's autogenerate can see them all."""

from app.models.catalog import Product, Seller
from app.models.customer import Customer
from app.models.order import Order, OrderItem
from app.models.returns import Return, SimCustomerPersona, SimReturnLabel
from app.models.scoring import CustomerFeatures, ReviewCase, RiskScore, Rule
from app.models.user import User

__all__ = [
    "Customer",
    "CustomerFeatures",
    "Order",
    "OrderItem",
    "Product",
    "Return",
    "ReviewCase",
    "RiskScore",
    "Rule",
    "Seller",
    "SimCustomerPersona",
    "SimReturnLabel",
    "User",
]
