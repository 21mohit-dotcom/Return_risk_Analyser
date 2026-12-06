"""Import every model here so Alembic's autogenerate can see them all."""

from app.models.customer import Customer

__all__ = ["Customer"]
