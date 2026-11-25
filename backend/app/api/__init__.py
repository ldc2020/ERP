#!/usr/bin/env python
# -*- coding: utf-8 -*-

from fastapi import APIRouter
from .system import SystemRouter
from app.modules.chat.router import router as ChatRouter
from app.modules.workplace.router import router as WorkplaceRouter


ApiRouter = APIRouter()

ApiRouter.include_router(SystemRouter, prefix="/system")
ApiRouter.include_router(ChatRouter, prefix="/chat")
ApiRouter.include_router(WorkplaceRouter, prefix="/workplace")
