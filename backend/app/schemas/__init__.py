"""Pydantic schemas: the exact shape of every request and response.

FastAPI uses them to validate input (a wrong type gets a clear 422 error before our
code runs), to serialise output, and to write the OpenAPI docs at /docs.
They are kept apart from the SQLAlchemy models on purpose: the database can change
shape without breaking the public API, and private columns never leak by accident.
"""
