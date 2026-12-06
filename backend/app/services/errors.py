"""Business errors, independent of HTTP.

Services raise these; app/main.py turns each into the right HTTP status. That
keeps the business logic usable from jobs and tests without any web framework.
"""


class ServiceError(Exception):
    status_code = 400

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class NotFoundError(ServiceError):
    status_code = 404


class ConflictError(ServiceError):
    status_code = 409


class InvalidRequestError(ServiceError):
    status_code = 422
