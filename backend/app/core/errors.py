"""统一错误。

响应体固定为 {code, message, detail, retryable}；
code 取《错误码、状态机与审计设计》里的错误码，不用自由文本。
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("inspector")
LAST_ERROR: str | None = None  # 最近一次未处理的错误，供系统状态页展示（不含密钥与路径）


class AppError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        *,
        status: int = 400,
        detail: str | None = None,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.detail = detail
        self.retryable = retryable


def not_found(what: str, item_id: str) -> AppError:
    return AppError("SYS_NOT_FOUND", f"{what}不存在：{item_id}", status=404)


def invalid(message: str, detail: str | None = None) -> AppError:
    return AppError("SYS_INVALID_INPUT", message, status=422, detail=detail)


def conflict(message: str, detail: str | None = None) -> AppError:
    return AppError("SYS_CONFLICT", message, status=409, detail=detail)


def error_body(code: str, message: str, detail=None, retryable: bool = False) -> dict:
    """统一的响应体；中间件里也会用到。"""
    return {"code": code, "message": message, "detail": detail, "retryable": retryable}


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status,
            content=error_body(exc.code, exc.message, exc.detail, exc.retryable),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # 只回字段名和错误类型，不回用户提交的内容
        detail = [".".join(str(x) for x in err.get("loc", [])[1:]) + ": " + err.get("type", "") for err in exc.errors()]
        return JSONResponse(status_code=422, content=error_body("SYS_INVALID_INPUT", "请求参数不合法", detail))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        # 框架抛的 404、405 等也用统一结构，前端不用再猜英文原文
        code = "SYS_NOT_FOUND" if exc.status_code == 404 else f"HTTP_{exc.status_code}"
        message = "接口或页面不存在" if exc.status_code == 404 else "请求无法处理"
        return JSONResponse(status_code=exc.status_code, content=error_body(code, message, str(exc.detail)))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
        # 意外错误：细节只进日志，不回给前端（可能含服务器路径）
        log.exception("未处理的错误 %s %s", request.method, request.url.path)
        global LAST_ERROR
        LAST_ERROR = f"{type(exc).__name__}（{request.method} {request.url.path}）"
        return JSONResponse(
            status_code=500,
            content=error_body(
                "SYS_INTERNAL", "服务内部错误", "请查看 data/logs 下的日志；重启 scripts\\start.bat 可恢复", True
            ),
        )
