#!/usr/bin/env python
# -*- coding: utf-8 -*-

from typing import Union, Dict
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from app.core.router_class import OperationLogRoute
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import CustomOAuth2PasswordRequestForm
from app.core.dependencies import session_getter, redis_getter
from app.services.system import LoginService, CaptchaService
from app.services.system import device_session
from app.utils.response import SuccessResponse
from app.schemas.system import JWTOut, RefreshTokenPayload, CaptchaOut
from app.core.config import settings
from app.models.company import CompanyProfile
from redis.asyncio import Redis


router = APIRouter(route_class=OperationLogRoute)


@router.get("/config", summary="查询登录配置")
async def get_login_config(session: AsyncSession = Depends(session_getter)) -> JSONResponse:
    profile = await session.get(CompanyProfile, 1)
    return SuccessResponse({
        "captcha_enabled": settings.CAPTCHA_ENABLE,
        "company_name": profile.name if profile else None,
    })


@router.post("/login", response_model=JWTOut, summary="登录", description="登录")
async def login_for_access_token(
        request: Request,
        login_form: CustomOAuth2PasswordRequestForm = Depends(),
        session: AsyncSession = Depends(session_getter, scope="function"),
        redis: Redis = Depends(redis_getter),
) -> Union[JSONResponse, Dict]:
    user = await LoginService.authenticate_user(login_form, session, redis)
    if request.headers.get("X-ERP-Remember") == "1":
        tokens, secret = await device_session.remember(redis, user.id, user.username)
        old = request.cookies.get(device_session.COOKIE)
        if old:
            await redis.delete(device_session.PREFIX + device_session.device_id(old))
        response = SuccessResponse(tokens.model_dump(), msg="登录成功")
        response.set_cookie(
            device_session.COOKIE, secret, max_age=device_session.LIFETIME, httponly=True,
            secure=request.url.scheme == "https", samesite="strict", path=device_session.COOKIE_PATH,
        )
        return response
    login_token = await LoginService.create_token(user.username)

    if settings.DOCS_URL in request.headers.get("referer", ""):
        return login_token.model_dump()

    return SuccessResponse(login_token.model_dump(), msg="登录成功")


@router.post("/token/refresh", response_model=JWTOut, summary="刷新token", description="刷新token")
async def get_new_token(
        request: Request,
        payload: RefreshTokenPayload,
        session: AsyncSession = Depends(session_getter, scope="function"),
) -> JSONResponse:
    if payload.refresh_token.startswith(device_session.PREFIX):
        new_token = await device_session.renew(
            payload.refresh_token, request.cookies.get(device_session.COOKIE, ""), request.app.state.redis, session,
        )
    else:
        new_token = await LoginService.refresh_token(payload.refresh_token, session)
    return SuccessResponse(new_token.model_dump(), msg="刷新成功")


@router.post("/device/logout", summary="退出当前设备")
async def logout_device(request: Request, payload: RefreshTokenPayload) -> JSONResponse:
    response = SuccessResponse()
    secret = request.cookies.get(device_session.COOKIE)
    if secret and payload.refresh_token == device_session.PREFIX + device_session.device_id(secret):
        await request.app.state.redis.delete(payload.refresh_token)
        response.delete_cookie(device_session.COOKIE, path=device_session.COOKIE_PATH)
    return response


@router.post("/captcha/get", response_model=CaptchaOut, summary="获取验证码", description="获取登录验证码")
async def get_captcha_for_login(redis: Redis = Depends(redis_getter)) -> JSONResponse:
    captcha = await CaptchaService.get_captcha(redis)
    return SuccessResponse(captcha, msg="获取成功")
