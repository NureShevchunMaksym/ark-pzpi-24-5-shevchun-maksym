"""Помилки прикладного рівня з кодами, придатними для локалізації клієнтом."""


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, detail: str):
        super().__init__(detail)
        self.detail = detail


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class InvalidDataError(AppError):
    status_code = 422
    code = "invalid_data"


class UnavailableError(AppError):
    status_code = 503
    code = "unavailable"
