#!/usr/bin/env python
# -*- coding: utf-8 -*-

from fastapi import FastAPI, applications
from app.core.config import settings
from app.utils.tools import import_module
from app.core.exceptions import (
    CustomException,
    CustomExceptionHandler,
    HTTPException,
    HttpExceptionHandler,
    RequestValidationError,
    ValidationExceptionHandler,
    SQLAlchemyError,
    SQLAlchemyExceptionHandler,
    AllExceptionHandler
)
from app.api import ApiRouter
from contextlib import asynccontextmanager
from app.core.database import close_database, redis_connect
from app.core.logger import logger
from starlette.responses import HTMLResponse
from fastapi.openapi.docs import get_swagger_ui_html, get_redoc_html


@asynccontextmanager
async def lifespan(app: FastAPI) -> None:
    """
    自定义生命周期
    """

    await redis_connect(app, status=True)
    try:
        from app.modules.chat.bots import fail_interrupted_calls
        await fail_interrupted_calls()
    except Exception as error:  # 旧库尚未执行初始化升级时没有外呼表
        logger.warning(f"跳过清理机器人外呼记录：{error}")
    try:
        from app.modules.registry import enabled_keys
        if "intake" in enabled_keys():
            from app.modules.intake.service import fail_interrupted_jobs
            await fail_interrupted_jobs()
    except Exception as error:
        logger.warning(f"跳过清理未完成的识别：{error}")

    from app.modules.chat.push import scheduler as chat_push
    chat_push.start()
    try:
        yield
    finally:
        try:
            await chat_push.stop()
            await redis_connect(app, status=False)
        finally:
            await close_database()


def register_middlewares(app: FastAPI) -> None:
    """
    注册中间件
    """
    for middleware in reversed(settings.middleware):
        middleware = import_module(middleware)
        app.add_middleware(middleware)


def register_exceptions(app: FastAPI) -> None:
    """
    异常捕捉
    """
    app.add_exception_handler(CustomException, CustomExceptionHandler)
    app.add_exception_handler(HTTPException, HttpExceptionHandler)
    app.add_exception_handler(RequestValidationError, ValidationExceptionHandler)
    app.add_exception_handler(SQLAlchemyError, SQLAlchemyExceptionHandler)
    app.add_exception_handler(Exception, AllExceptionHandler)


def register_routers(app: FastAPI, prefix: str = "/") -> None:
    """
    注册根路由
    """
    app.include_router(ApiRouter, prefix=prefix)


def reset_api_docs() -> None:
    """
    修复Redoc API文档CDN无法访问的问题
    """

    def swagger_monkey_patch(*args, **kwargs):
        """
        修复Swagger API文档CDN无法访问的问题
        """
        return get_swagger_ui_html(
            *args, **kwargs,
            swagger_css_url="/static/swagger/swagger-ui/swagger-ui.css",
            swagger_js_url="/static/swagger/swagger-ui/swagger-ui-bundle.js",
            swagger_favicon_url="/static/swagger/favicon.png"
        )

    def redoc_monkey_patch(*args, **kwargs):
        return get_redoc_html(
            *args, **kwargs,
            redoc_js_url="/static/swagger/redoc/bundles/redoc.standalone.js",
            redoc_favicon_url="/static/swagger/favicon.png"
        )

    applications.get_swagger_ui_html = swagger_monkey_patch
    applications.get_redoc_html = redoc_monkey_patch
