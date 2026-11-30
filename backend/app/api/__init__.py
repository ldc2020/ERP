#!/usr/bin/env python
# -*- coding: utf-8 -*-

from fastapi import APIRouter
from .system import SystemRouter
from app.modules.registry import build_module_router, enabled_modules


ApiRouter = APIRouter()

ApiRouter.include_router(SystemRouter, prefix="/system")
# 聊天、工作台和按 ERP_MODULES 启用的业务模块，见 app/modules/registry.py。
ApiRouter.include_router(build_module_router(enabled_modules()))
