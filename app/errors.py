import logging

import psycopg
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class ErrorBody(BaseModel):
    code: str
    message: str


class FieldError(BaseModel):
    field: list[str | int]
    reason: str


class ValidationErrorBody(ErrorBody):
    errors: list[FieldError]


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message


def register_errors(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(request: Request, exc: ApiError):
        return JSONResponse({"code": exc.code, "message": exc.message}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        # Pydantic 오류의 input에는 비밀번호를 포함한 요청 본문이 들어갈 수 있다.
        body = ValidationErrorBody(
            code="VALIDATION_FAILED",
            message="요청 값을 확인해 주세요.",
            errors=[
                FieldError(field=list(item["loc"]), reason=item["type"]) for item in exc.errors()
            ],
        )
        return JSONResponse(body.model_dump(), status_code=422)

    @app.exception_handler(psycopg.errors.ReadOnlySqlTransaction)
    @app.exception_handler(psycopg.OperationalError)
    async def database_unavailable(request: Request, exc: psycopg.Error):
        logger.warning("DB 요청 실패 (%s)", type(exc).__name__)
        return JSONResponse(
            {"code": "DATABASE_UNAVAILABLE", "message": "잠시 후 다시 시도해 주세요."},
            status_code=503,
        )

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.error("요청 처리 실패 (%s)", type(exc).__name__)
        return JSONResponse(
            {"code": "INTERNAL_ERROR", "message": "요청을 처리하지 못했어요."}, status_code=500
        )
