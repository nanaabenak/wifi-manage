"""HTTP exceptions and service-layer errors for consistent API responses."""

from fastapi import HTTPException, status


class ServiceError(Exception):
    """Business-rule failure translated to HTTP by routers."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "service_error",
        status_code: int = 400,
        data: dict | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        # Structured context the client needs to act on the refusal, e.g. which
        # devices occupy the two slots when a third one is turned away.
        self.data = data


def raise_http(err: ServiceError) -> None:
    detail = {"message": err.message, "code": err.code}
    if err.data:
        detail["data"] = err.data
    raise HTTPException(status_code=err.status_code, detail=detail)


def not_found(entity: str = "Resource") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"message": f"{entity} not found", "code": "not_found"},
    )


def forbidden(message: str = "Forbidden") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"message": message, "code": "forbidden"},
    )


def unauthorized(message: str = "Unauthorized") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"message": message, "code": "unauthorized"},
        headers={"WWW-Authenticate": "Bearer"},
    )
