"""群机器人：入站推送（外部系统往群里发消息）与外呼（被 @ 时调用外部接口并回复）。"""

import asyncio
import base64
import hashlib
import hmac
import json
import secrets
import time
from datetime import timedelta
from typing import Literal, Optional
from uuid import uuid4

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import session_connect
from app.core.dependencies import get_current_user, session_getter
from app.core.exceptions import CustomException
from app.core.outbound import OutboundError, post, validate_public_url
from app.models.system import UserModel
from app.modules.chat.models import ChatBot, ChatBotCall, ChatConversation, ChatMember, ChatMessage
from app.modules.chat.push import scheduler as push_scheduler
from app.modules.chat.service import ChatService, _display, _error, _now, _users, serialize_messages
from app.modules.common import has_permission
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


OUTGOING_PERMISSION = "chat:bot:outgoing"
BOTS_PER_GROUP = 10
INBOUND_PER_MINUTE = 20
INBOUND_MAX_BYTES = 32 * 1024
SIGN_WINDOW_MS = 5 * 60 * 1000

bot_router = APIRouter(tags=["群机器人"])

# 后台外呼使用独立会话；测试可替换为临时库的会话。
session_factory = session_connect


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def inbound_sign(secret: str, timestamp: str) -> str:
    """与钉钉自定义机器人加签相同：Base64(HMAC-SHA256(secret, timestamp + "\\n" + secret))。"""

    digest = hmac.new(secret.encode(), f"{timestamp}\n{secret}".encode(), hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


def outgoing_sign(secret: str, timestamp: str, body: bytes) -> str:
    digest = hmac.new(secret.encode(), timestamp.encode() + b"\n" + body, hashlib.sha256).digest()
    return base64.b64encode(digest).decode()


class BotInput(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    avatar: Optional[str] = Field(default=None, max_length=255)
    description: Optional[str] = Field(default=None, max_length=200)
    sign_required: bool = False
    outgoing_url: Optional[str] = Field(default=None, max_length=500)
    outgoing_enabled: bool = False

    @field_validator("name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("机器人名称不能为空")
        return value.strip()

    @field_validator("outgoing_url")
    @classmethod
    def blank_url(cls, value: Optional[str]) -> Optional[str]:
        return value.strip() or None if value is not None else None


class BotUpdate(BotInput):
    name: Optional[str] = Field(default=None, min_length=1, max_length=30)
    sign_required: Optional[bool] = None
    outgoing_enabled: Optional[bool] = None


def _bot_data(bot: ChatBot, manager: bool) -> dict:
    data = {
        "id": bot.id, "conversation_id": bot.conversation_id, "name": bot.name, "avatar": bot.avatar,
        "description": bot.description, "sign_required": bot.sign_required,
        "outgoing_enabled": bot.outgoing_enabled, "created_at": bot.created_at.isoformat(),
    }
    if manager:
        data["outgoing_url"] = bot.outgoing_url
    return data


def _credentials(bot: ChatBot) -> dict:
    token = secrets.token_urlsafe(32)
    bot.token_hash = _hash(token)
    bot.secret = secrets.token_hex(24)
    return {"webhook_path": f"{settings.API_PREFIX}/chat/hooks/{token}", "secret": bot.secret}


async def _owned_bot(session: AsyncSession, user_id: int, bot_id: int) -> tuple[ChatConversation, ChatBot]:
    bot = await session.scalar(select(ChatBot).where(ChatBot.id == bot_id, ChatBot.deleted_at.is_(None)))
    if bot is None:
        raise _error("机器人不存在", 404)
    conversation, _ = await ChatService._group(session, user_id, bot.conversation_id, owner=True)
    return conversation, bot


def _check_outgoing(auth: Auth, url: Optional[str], enabled: bool) -> None:
    if not has_permission(auth, OUTGOING_PERMISSION):
        raise _error("配置外呼需要管理员授予「配置机器人外呼」权限", 403)
    if enabled and not url:
        raise _error("开启外呼前请填写外呼地址")
    if url:
        try:
            validate_public_url(url, settings.CHAT_BOT_ALLOW_PRIVATE_NETWORK)
        except OutboundError as error:
            raise _error(f"外呼地址不可用：{error}")


@bot_router.get("/groups/{conversation_id}/bots", summary="查询群机器人")
async def list_bots(conversation_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    _, member = await ChatService._member(auth.session, auth.user.id, conversation_id)
    bots = (await auth.session.scalars(select(ChatBot).where(
        ChatBot.conversation_id == conversation_id, ChatBot.deleted_at.is_(None),
    ).order_by(ChatBot.id))).all()
    manager = member.role == "owner"
    return SuccessResponse({
        "items": [_bot_data(bot, manager) for bot in bots],
        "can_manage": manager,
        "can_configure_outgoing": manager and has_permission(auth, OUTGOING_PERMISSION),
    })


@bot_router.post("/groups/{conversation_id}/bots", summary="添加群机器人")
async def create_bot(data: BotInput, conversation_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    session = auth.session
    await ChatService._group(session, auth.user.id, conversation_id, owner=True)
    if data.outgoing_url or data.outgoing_enabled:
        _check_outgoing(auth, data.outgoing_url, data.outgoing_enabled)
    count = await session.scalar(select(func.count()).select_from(ChatBot).where(
        ChatBot.conversation_id == conversation_id, ChatBot.deleted_at.is_(None),
    ))
    if count >= BOTS_PER_GROUP:
        raise _error(f"每个群最多 {BOTS_PER_GROUP} 个机器人")
    bot = ChatBot(
        conversation_id=conversation_id, name=data.name, avatar=data.avatar, description=data.description,
        sign_required=data.sign_required, outgoing_url=data.outgoing_url, outgoing_enabled=data.outgoing_enabled,
        created_by=auth.user.id,
    )
    credentials = _credentials(bot)
    session.add(bot)
    await session.flush()
    notice = "，@它的消息会发送到外部服务" if bot.outgoing_enabled else ""
    await ChatService.system_message(
        session, conversation_id, f"{_display(auth.user)} 添加了群机器人「{bot.name}」{notice}", actor_id=auth.user.id,
        extra={"event": "bot_add", "actor": auth.user.id, "bot": bot.id},
    )
    await session.refresh(bot)
    return SuccessResponse({**_bot_data(bot, True), **credentials})


@bot_router.patch("/bots/{bot_id}", summary="修改群机器人")
async def update_bot(data: BotUpdate, bot_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    session = auth.session
    conversation, bot = await _owned_bot(session, auth.user.id, bot_id)
    fields = data.model_dump(exclude_unset=True)
    if "outgoing_url" in fields or "outgoing_enabled" in fields:
        url = fields.get("outgoing_url", bot.outgoing_url)
        enabled = fields.get("outgoing_enabled", bot.outgoing_enabled)
        _check_outgoing(auth, url, bool(enabled))
    was_outgoing = bot.outgoing_enabled
    for key in ("name", "avatar", "description", "sign_required", "outgoing_url", "outgoing_enabled"):
        if key in fields and (fields[key] is not None or key in ("avatar", "description", "outgoing_url")):
            setattr(bot, key, fields[key])
    if bot.outgoing_enabled and not bot.outgoing_url:
        bot.outgoing_enabled = False
    await session.flush()
    if bot.outgoing_enabled and not was_outgoing:
        await ChatService.system_message(
            session, conversation.id,
            f"{_display(auth.user)} 开启了机器人「{bot.name}」的外呼，@它的消息会发送到外部服务",
            actor_id=auth.user.id, extra={"event": "bot_outgoing", "actor": auth.user.id, "bot": bot.id},
        )
    return SuccessResponse(_bot_data(bot, True))


@bot_router.post("/bots/{bot_id}/reset", summary="重置机器人入站地址与密钥")
async def reset_bot(bot_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    _, bot = await _owned_bot(auth.session, auth.user.id, bot_id)
    credentials = _credentials(bot)
    await auth.session.flush()
    return SuccessResponse({**_bot_data(bot, True), **credentials})


@bot_router.delete("/bots/{bot_id}", summary="删除群机器人")
async def delete_bot(bot_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    conversation, bot = await _owned_bot(auth.session, auth.user.id, bot_id)
    bot.deleted_at = _now()
    bot.outgoing_enabled = False
    await auth.session.flush()
    await ChatService.system_message(
        auth.session, conversation.id, f"{_display(auth.user)} 移除了群机器人「{bot.name}」", actor_id=auth.user.id,
        extra={"event": "bot_remove", "actor": auth.user.id, "bot": bot.id},
    )
    return SuccessResponse({"id": bot.id})


@bot_router.get("/bots/{bot_id}/calls", summary="查询机器人最近的外呼记录")
async def list_calls(bot_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    _, bot = await _owned_bot(auth.session, auth.user.id, bot_id)
    calls = (await auth.session.scalars(select(ChatBotCall).where(
        ChatBotCall.bot_id == bot.id,
    ).order_by(ChatBotCall.id.desc()).limit(50))).all()
    return SuccessResponse([{
        "id": call.id, "message_id": call.message_id, "status": call.status, "http_status": call.http_status,
        "latency_ms": call.latency_ms, "error": call.error, "reply_message_id": call.reply_message_id,
        "created_at": call.created_at.isoformat(),
        "finished_at": call.finished_at.isoformat() if call.finished_at else None,
    } for call in calls])


# ---------------------------------------------------------------------- 入站推送

class _Text(BaseModel):
    content: str


class _Markdown(BaseModel):
    title: Optional[str] = None
    text: str


class _At(BaseModel):
    usernames: list[str] = Field(default_factory=list, max_length=50)
    all: bool = False


class InboundMessage(BaseModel):
    msgtype: Literal["text", "markdown"]
    text: Optional[_Text] = None
    markdown: Optional[_Markdown] = None
    at: _At = Field(default_factory=_At)
    msg_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    reply_to: Optional[int] = Field(default=None, gt=0)

    def body(self) -> tuple[str, str]:
        if self.msgtype == "text":
            if self.text is None:
                raise ValueError("缺少 text.content")
            return "text", self.text.content
        if self.markdown is None:
            raise ValueError("缺少 markdown.text")
        return "markdown", self.markdown.text


async def post_bot_message(
    session: AsyncSession, bot: ChatBot, kind: str, content: str, mentions: list[dict] | None = None,
    reply_to_id: Optional[int] = None, bot_msg_id: Optional[str] = None,
) -> ChatMessage:
    # 与员工发消息相同，锁住会话行保证消息 ID 按提交顺序可见。
    conversation = await session.scalar(select(ChatConversation).where(
        ChatConversation.id == bot.conversation_id,
    ).with_for_update())
    if conversation is None or conversation.dissolved_at is not None:
        raise _error("群聊已解散", 410)
    content = content.strip()
    if len(content) > 4000:
        content = content[:3999] + "…"
    message = ChatMessage(
        conversation_id=bot.conversation_id, sender_id=None, sender_type="bot", bot_id=bot.id, kind=kind,
        client_id=uuid4(), content=content, mentions=mentions or [], reply_to_id=reply_to_id, bot_msg_id=bot_msg_id,
    )
    session.add(message)
    await session.flush()
    return message


@bot_router.post("/hooks/{token}", summary="群机器人入站推送（无需登录）")
async def inbound(
    request: Request,
    token: str = Path(min_length=10, max_length=100),
    timestamp: Optional[str] = Query(default=None, max_length=20),
    sign: Optional[str] = Query(default=None, max_length=200),
    session: AsyncSession = Depends(session_getter),
):
    raw = await request.body()
    if len(raw) > INBOUND_MAX_BYTES:
        raise _error("请求体不能超过 32KB", 413)
    bot = await session.scalar(select(ChatBot).where(
        ChatBot.token_hash == _hash(token), ChatBot.deleted_at.is_(None),
    ).with_for_update())
    if bot is None:
        raise _error("机器人不存在或地址已重置", 404)
    if await session.scalar(select(ChatConversation.dissolved_at).where(ChatConversation.id == bot.conversation_id)):
        raise _error("群聊已解散", 410)
    if bot.sign_required:
        if not timestamp or not sign or not timestamp.isdigit():
            raise _error("缺少签名参数 timestamp 和 sign", 403)
        if abs(int(time.time() * 1000) - int(timestamp)) > SIGN_WINDOW_MS:
            raise _error("签名已过期，请检查服务器时间", 403)
        if not hmac.compare_digest(inbound_sign(bot.secret, timestamp), sign):
            raise _error("签名不正确", 403)
    try:
        payload = InboundMessage.model_validate(json.loads(raw or b"null"))
    except (ValueError, ValidationError):
        raise _error("消息格式不正确，参考 msgtype、text.content 或 markdown.text")
    try:
        kind, content = payload.body()
    except ValueError as error:
        raise _error(str(error))
    if not content.strip():
        raise _error("消息内容不能为空")
    if len(content) > 4000:
        raise _error("消息内容不能超过 4000 字")
    if payload.msg_id:
        existing = await session.scalar(select(ChatMessage.id).where(
            ChatMessage.bot_id == bot.id, ChatMessage.bot_msg_id == payload.msg_id,
        ))
        if existing is not None:
            return SuccessResponse({"message_id": existing, "duplicate": True})
    recent = await session.scalar(select(func.count()).select_from(ChatMessage).where(
        ChatMessage.bot_id == bot.id, ChatMessage.created_at > func.now() - timedelta(minutes=1),
    ))
    if recent >= INBOUND_PER_MINUTE:
        raise _error(f"推送过于频繁，每分钟最多 {INBOUND_PER_MINUTE} 条", 429)
    mentions = []
    if payload.at.usernames:
        rows = await session.scalars(select(ChatMember.user_id).join(UserModel, UserModel.id == ChatMember.user_id).where(
            ChatMember.conversation_id == bot.conversation_id, ChatMember.left_at.is_(None),
            UserModel.username.in_(payload.at.usernames),
        ))
        mentions = [{"type": "user", "id": user_id} for user_id in sorted(set(rows))]
    if payload.at.all:
        mentions.append({"type": "all"})
    reply_to = None
    if payload.reply_to is not None:
        reply_to = await session.scalar(select(ChatMessage.id).where(
            ChatMessage.id == payload.reply_to, ChatMessage.conversation_id == bot.conversation_id,
        ))
        if reply_to is None:
            raise _error("reply_to 指向的消息不在本群")
    message = await post_bot_message(session, bot, kind, content, mentions, reply_to, payload.msg_id)
    push_scheduler.notify(bot.conversation_id, message.id)
    return SuccessResponse({"message_id": message.id})


# ---------------------------------------------------------------------- 外呼

async def _load_call(call_id: int):
    async with session_factory() as session:
        async with session.begin():
            call = await session.scalar(select(ChatBotCall).where(ChatBotCall.id == call_id))
            if call is None or call.status != "pending":
                return None
            bot = await session.get(ChatBot, call.bot_id)
            message = await session.get(ChatMessage, call.message_id)
            conversation = await session.get(ChatConversation, message.conversation_id)
            sender = (await _users(session, [message.sender_id])).get(message.sender_id)
            serialized = (await serialize_messages(session, [message]))[0]
    payload = {
        "event": "mention",
        "call_id": str(call.call_id),
        "bot": {"id": bot.id, "name": bot.name},
        "conversation": {"id": conversation.id, "name": conversation.name},
        "message": {
            "id": message.id, "content": message.content, "mentions": serialized["mentions"],
            "created_at": serialized["created_at"],
        },
        "sender": {"id": sender.id, "username": sender.username, "name": sender.name} if sender else None,
    }
    return call, bot, payload


def _reply_of(status: int, data: bytes) -> tuple[Optional[str], Optional[str]]:
    """返回 (kind, content)；没有回复时为 (None, None)，格式错误抛出 OutboundError。"""

    if not 200 <= status < 300:
        raise OutboundError(f"外部接口返回状态 {status}")
    if not data.strip():
        return None, None
    try:
        reply = InboundMessage.model_validate(json.loads(data))
        kind, content = reply.body()
    except (ValueError, ValidationError):
        raise OutboundError("回复格式不正确")
    if not content.strip():
        return None, None
    return kind, content


async def _dispatch_one(call_id: int) -> None:
    loaded = await _load_call(call_id)
    if loaded is None:
        return
    call, bot, payload = loaded
    body = json.dumps(payload, ensure_ascii=False).encode()
    timestamp = str(int(time.time() * 1000))
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": "ERP-ChatBot/1.0",
        "X-ERP-Timestamp": timestamp,
        "X-ERP-Signature": outgoing_sign(bot.secret, timestamp, body),
        "X-ERP-Call-Id": str(call.call_id),
    }
    started = time.monotonic()
    status, kind, content, error = None, None, None, None
    try:
        status, data = await post(
            bot.outgoing_url, body, headers, timeout=settings.CHAT_BOT_TIMEOUT,
            allow_private=settings.CHAT_BOT_ALLOW_PRIVATE_NETWORK,
        )
        kind, content = _reply_of(status, data)
    except OutboundError as failure:
        error = str(failure)
    latency = int((time.monotonic() - started) * 1000)
    async with session_factory() as session:
        async with session.begin():
            current = await session.scalar(select(ChatBotCall).where(ChatBotCall.id == call_id).with_for_update())
            if current is None or current.status != "pending":
                return
            bot = await session.get(ChatBot, current.bot_id)
            reply_id = None
            try:
                if error is not None:
                    reply = await post_bot_message(
                        session, bot, "text", f"机器人暂时无法响应（{error}）", reply_to_id=current.message_id,
                    )
                    reply_id = reply.id
                elif content:
                    reply = await post_bot_message(session, bot, kind, content, reply_to_id=current.message_id)
                    reply_id = reply.id
            except CustomException:
                pass  # 群在外呼期间被解散
            current.status = "failed" if error else "success"
            current.http_status, current.latency_ms, current.error = status, latency, error
            current.reply_message_id, current.finished_at = reply_id, _now()
    if reply_id is not None:
        push_scheduler.notify(bot.conversation_id, reply_id)


async def dispatch_calls(call_ids: list[int]) -> None:
    await asyncio.gather(*(_dispatch_one(call_id) for call_id in call_ids), return_exceptions=True)


async def fail_interrupted_calls() -> int:
    """单进程部署启动时没有进行中的外呼，残留的 pending 记录来自上次中断。"""

    async with session_factory() as session:
        async with session.begin():
            result = await session.execute(update(ChatBotCall).where(ChatBotCall.status == "pending").values(
                status="failed", error="服务重启，调用未完成", finished_at=func.now(),
            ))
            await session.execute(ChatBotCall.__table__.delete().where(
                ChatBotCall.created_at < func.now() - timedelta(days=30),
            ))
            return result.rowcount or 0
