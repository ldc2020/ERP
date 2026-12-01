"""新消息推送到手机锁屏：Web Push（iPhone 主屏幕 App、电脑浏览器）与 App 图标上的未读数。

- 订阅：前端用本实例的 VAPID 公钥向浏览器自带的推送服务订阅，再把订阅地址和密钥交给后端保存。
- 推送：消息入库后等待 CHAT_PUSH_DELAY 秒，只推给仍未读的会话成员；同一会话在等待期内的多条消息
  合并成一条通知，通知附带该员工的未读总数，用来更新 App 图标右上角的红色数字。
- 加密：通知内容按 RFC 8291（aes128gcm）加密，推送服务看不到内容；VAPID 按 RFC 8292 签名。
- 密钥：VAPID 私钥由 SECRET_KEY 派生，不需要额外配置。更换 SECRET_KEY 后，设备下次打开 App 时自动重新订阅。

订阅地址由浏览器提供，只接受苹果、谷歌、Mozilla、微软推送服务的 https 地址，并经 outbound 拒绝内网地址。
单进程部署：待推送的会话保存在进程内，服务重启时尚未发出的几秒内的通知会丢失，消息本身不受影响。
"""

import asyncio
import base64
import json
import os
import re
import time
from datetime import datetime, timezone
from functools import lru_cache
from typing import Optional
from urllib.parse import urlsplit

import jwt
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import and_, delete, exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import session_connect
from app.core.dependencies import get_current_user
from app.core.logger import logger
from app.core.outbound import OutboundError, post
from app.models.system import UserModel
from app.modules.chat.models import ChatConversation, ChatMember, ChatMessage, ChatPushSubscription
from app.modules.chat.service import ChatService, _error, serialize_messages
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


push_router = APIRouter(tags=["新消息通知"])

# 后台推送使用独立会话；测试可替换为临时库的会话。
session_factory = session_connect

SUBSCRIPTIONS_PER_USER = 10
MAX_FAILURES = 10
PREVIEW_CHARS = 120
RECORD_SIZE = 4096
CONCURRENT_SENDS = 8
MESSAGES_PER_RUN = 200
# 浏览器的推送服务：Safari（含 iPhone 主屏幕 App）、Chrome、Firefox、Edge
PUSH_HOSTS = {"web.push.apple.com", "fcm.googleapis.com", "updates.push.services.mozilla.com"}
PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com")
FALLBACK_SUBJECT = "mailto:erp-push@example.com"
_P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _point(key: ec.EllipticCurvePrivateKey | ec.EllipticCurvePublicKey) -> bytes:
    public = key.public_key() if isinstance(key, ec.EllipticCurvePrivateKey) else key
    return public.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)


# ---------------------------------------------------------------------- VAPID 与加密

@lru_cache(maxsize=4)
def _vapid_key(secret: str) -> ec.EllipticCurvePrivateKey:
    seed = HKDF(
        algorithm=hashes.SHA256(), length=48, salt=b"erp-chat-web-push", info=b"vapid p-256 private key",
    ).derive(secret.encode())
    return ec.derive_private_key(int.from_bytes(seed, "big") % (_P256_ORDER - 1) + 1, ec.SECP256R1())


def vapid_key() -> ec.EllipticCurvePrivateKey:
    return _vapid_key(settings.SECRET_KEY)


def public_key() -> str:
    """前端订阅时使用的 applicationServerKey（base64url 编码的未压缩公钥）。"""

    return _b64(_point(vapid_key()))


def vapid_authorization(endpoint: str, subject: Optional[str]) -> str:
    parts = urlsplit(endpoint)
    token = jwt.encode({
        "aud": f"{parts.scheme}://{parts.netloc}",
        "exp": int(time.time()) + 12 * 3600,
        "sub": subject or FALLBACK_SUBJECT,
    }, vapid_key(), algorithm="ES256")
    return f"vapid t={token}, k={public_key()}"


def encrypt(plaintext: bytes, p256dh: str, auth: str, *, salt: Optional[bytes] = None,
            sender: Optional[ec.EllipticCurvePrivateKey] = None) -> bytes:
    """RFC 8291 aes128gcm：单个记录，返回带头部（salt、记录大小、发送方公钥）的请求体。"""

    receiver_point = _unb64(p256dh)
    receiver = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), receiver_point)
    sender = sender or ec.generate_private_key(ec.SECP256R1())
    sender_point = _point(sender)
    salt = salt or os.urandom(16)
    shared = sender.exchange(ec.ECDH(), receiver)
    ikm = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=_unb64(auth),
        info=b"WebPush: info\x00" + receiver_point + sender_point,
    ).derive(shared)
    cek = HKDF(algorithm=hashes.SHA256(), length=16, salt=salt, info=b"Content-Encoding: aes128gcm\x00").derive(ikm)
    nonce = HKDF(algorithm=hashes.SHA256(), length=12, salt=salt, info=b"Content-Encoding: nonce\x00").derive(ikm)
    record = AESGCM(cek).encrypt(nonce, plaintext + b"\x02", None)
    return salt + RECORD_SIZE.to_bytes(4, "big") + bytes([len(sender_point)]) + sender_point + record


def allowed_endpoint(endpoint: str) -> bool:
    try:
        parts = urlsplit(endpoint)
        port = parts.port
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    return (
        parts.scheme == "https" and not parts.username and not parts.password and port in (None, 443)
        and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES))
    )


def _valid_keys(p256dh: str, auth: str) -> bool:
    try:
        point = _unb64(p256dh)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), point)
        return len(point) == 65 and len(_unb64(auth)) >= 16
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------- 发送

class _Gone(Exception):
    pass


async def _send(subscription: ChatPushSubscription, payload: dict, slots: asyncio.Semaphore) -> None:
    """发出一条通知；订阅已失效时抛出 _Gone，其他失败抛出 OutboundError。"""

    body = encrypt(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(),
        subscription.p256dh, subscription.auth,
    )
    headers = {
        "Content-Type": "application/octet-stream",
        "Content-Encoding": "aes128gcm",
        "TTL": "86400",
        "Urgency": "high",
        "Authorization": vapid_authorization(subscription.endpoint, subscription.subject),
        "User-Agent": "ERP-Chat-Push/1.0",
    }
    async with slots:
        status, data = await post(
            subscription.endpoint, body, headers, timeout=settings.CHAT_PUSH_TIMEOUT, max_bytes=16 * 1024,
        )
    if status in (404, 410):
        raise _Gone()
    if not 200 <= status < 300:
        reason = data[:120].decode("utf-8", "replace").strip()
        raise OutboundError(f"推送服务返回 {status} {reason}".strip())


async def deliver(pairs: list[tuple[ChatPushSubscription, dict]]) -> dict:
    """并发发送并记录结果：失效的订阅删除，连续失败过多的订阅也删除。"""

    slots = asyncio.Semaphore(CONCURRENT_SENDS)
    results = await asyncio.gather(*(_send(item, payload, slots) for item, payload in pairs), return_exceptions=True)
    sent, gone, failed = [], [], {}
    for (item, _), result in zip(pairs, results):
        if result is None:
            sent.append(item.id)
        elif isinstance(result, _Gone):
            gone.append(item.id)
        else:
            failed[item.id] = str(result)[:200] if isinstance(result, OutboundError) else "发送失败"
            if not isinstance(result, OutboundError):
                logger.opt(exception=result).warning("聊天推送发送异常")
    async with session_factory() as session:
        async with session.begin():
            if sent:
                await session.execute(update(ChatPushSubscription).where(ChatPushSubscription.id.in_(sent)).values(
                    failures=0, last_error=None,
                ))
            for subscription_id, error in failed.items():
                await session.execute(update(ChatPushSubscription).where(
                    ChatPushSubscription.id == subscription_id,
                ).values(failures=ChatPushSubscription.failures + 1, last_error=error))
            await session.execute(delete(ChatPushSubscription).where(
                ChatPushSubscription.id.in_(gone) | (ChatPushSubscription.failures >= MAX_FAILURES),
            ))
    return {"sent": len(sent), "failed": len(failed) + len(gone)}


# ---------------------------------------------------------------------- 通知内容

def _preview(message: dict) -> str:
    content = re.sub(r"\s+", " ", message["content"]).strip()
    if message["kind"] == "markdown":
        content = re.sub(r"\(https?:[^)]*\)", "", content)
        content = re.sub(r"\s+", " ", re.sub(r"[#*`>\[\]_-]+", "", content)).strip()
    return content


def _sender_name(message: dict) -> str:
    sender = message.get("sender") or {}
    return sender.get("name") or sender.get("username") or ("机器人" if message["sender_type"] == "bot" else "同事")


def notification(conversation: ChatConversation, message: dict, unread: int, total: int, mentioned: bool) -> dict:
    """单聊：标题是对方名字；群聊：标题是群名，正文带发送人。多条未读时前面加「[n条]」。"""

    text = _preview(message)
    if conversation.kind == "group":
        title = conversation.name or "群聊"
        text = f"{_sender_name(message)}：{text}"
    else:
        title = _sender_name(message)
    prefix = ("[有人@我]" if mentioned else "") + (f"[{unread}条]" if unread > 1 else "")
    body = prefix + text
    if len(body) > PREVIEW_CHARS:
        body = body[:PREVIEW_CHARS - 1] + "…"
    return {
        "title": title, "body": body, "tag": f"chat-{conversation.id}",
        "url": f"/chat?c={conversation.id}", "conversation_id": conversation.id, "badge": total,
    }


def _mentions(message: ChatMessage, user_id: int) -> bool:
    return any(
        item.get("type") == "all" or (item.get("type") == "user" and item.get("id") == user_id)
        for item in message.mentions or []
    )


async def _unread_counts(session: AsyncSession, user_ids: list[int], conversation_id: Optional[int] = None) -> dict:
    """未读总数与会话列表一致；指定会话时只数员工和机器人的消息，用于通知里的「[n条]」。"""

    floor = func.greatest(ChatMember.visible_from_id, ChatMember.last_read_id)
    statement = select(ChatMember.user_id, func.count(ChatMessage.id)).join(ChatMessage, and_(
        ChatMessage.conversation_id == ChatMember.conversation_id, ChatMessage.id > floor,
    )).where(ChatMember.user_id.in_(user_ids), ChatMember.left_at.is_(None)).group_by(ChatMember.user_id)
    if conversation_id is not None:
        statement = statement.where(
            ChatMember.conversation_id == conversation_id, ChatMessage.sender_type.in_(("user", "bot")),
        )
    return dict((await session.execute(statement)).all())


async def push_conversation(conversation_id: int, after_id: int) -> int:
    """把会话中 ID 大于 after_id 的新消息推给仍未读的成员，返回处理到的最大消息 ID。"""

    async with session_factory() as session:
        # 只看最近的一批消息：通知只显示最后一条，条数取会话的未读数
        messages = list((await session.scalars(select(ChatMessage).where(
            ChatMessage.conversation_id == conversation_id, ChatMessage.id > after_id,
        ).order_by(ChatMessage.id.desc()).limit(MESSAGES_PER_RUN))).all())
        messages.reverse()
        if not messages:
            return after_id
        last_id = messages[-1].id
        # 系统提示（改群名、进出群等）计入未读，但不单独弹通知
        notable = [item for item in messages if item.sender_type in ("user", "bot")]
        if not notable:
            return last_id
        floor = func.greatest(ChatMember.visible_from_id, ChatMember.last_read_id)
        members = (await session.execute(select(ChatMember.user_id, floor.label("floor")).join(
            UserModel, UserModel.id == ChatMember.user_id,
        ).where(
            ChatMember.conversation_id == conversation_id, ChatMember.left_at.is_(None), UserModel.available.is_(True),
            exists().where(ChatPushSubscription.user_id == ChatMember.user_id),
        ))).all()
        targets = {}
        for member in members:
            batch = [item for item in notable if item.id > member.floor and item.sender_id != member.user_id]
            if batch:
                targets[member.user_id] = batch
        if not targets:
            return last_id
        user_ids = list(targets)
        conversation = await session.get(ChatConversation, conversation_id)
        in_conversation = await _unread_counts(session, user_ids, conversation_id)
        totals = await _unread_counts(session, user_ids)
        latest = {batch[-1].id: batch[-1] for batch in targets.values()}
        serialized = {item["id"]: item for item in await serialize_messages(session, list(latest.values()))}
        subscriptions = list((await session.scalars(select(ChatPushSubscription).where(
            ChatPushSubscription.user_id.in_(user_ids),
        ))).all())
    pairs = []
    for subscription in subscriptions:
        batch = targets[subscription.user_id]
        payload = notification(
            conversation, serialized[batch[-1].id],
            unread=in_conversation.get(subscription.user_id, len(batch)),
            total=totals.get(subscription.user_id, 0),
            mentioned=any(_mentions(item, subscription.user_id) for item in batch),
        )
        pairs.append((subscription, payload))
    if pairs:
        await deliver(pairs)
    return last_id


class PushScheduler:
    """按会话合并推送：会话第一条新消息到达后等 CHAT_PUSH_DELAY 秒，再一次处理期间的所有消息。"""

    def __init__(self):
        self.enabled = False
        self._waiting: dict[int, int] = {}
        self._pushed: dict[int, int] = {}
        self._tasks: set[asyncio.Task] = set()

    def start(self) -> None:
        self.enabled = True

    async def stop(self) -> None:
        self.enabled = False
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._waiting.clear()
        self._pushed.clear()

    def notify(self, conversation_id: int, message_id: int) -> None:
        """消息写入后调用；调用时事务可能尚未提交，等待期结束后才读取。"""

        if not self.enabled:
            return
        if conversation_id in self._waiting:
            self._waiting[conversation_id] = min(self._waiting[conversation_id], message_id)
            return
        self._waiting[conversation_id] = message_id
        task = asyncio.get_running_loop().create_task(self._run(conversation_id))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _run(self, conversation_id: int) -> None:
        await asyncio.sleep(settings.CHAT_PUSH_DELAY)
        first = self._waiting.pop(conversation_id)
        after_id = max(first - 1, self._pushed.get(conversation_id, 0))
        try:
            done = await push_conversation(conversation_id, after_id)
            self._pushed[conversation_id] = max(self._pushed.get(conversation_id, 0), done)
        except Exception:
            logger.exception(f"会话 {conversation_id} 的新消息推送失败")


scheduler = PushScheduler()


# ---------------------------------------------------------------------- 接口

class _Keys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=200)
    auth: str = Field(min_length=16, max_length=100)


class SubscriptionInput(BaseModel):
    endpoint: str = Field(min_length=20, max_length=1000)
    keys: _Keys


class EndpointInput(BaseModel):
    endpoint: Optional[str] = Field(default=None, max_length=1000)


def _subject(request: Request) -> Optional[str]:
    origin = request.headers.get("origin") or ""
    parts = urlsplit(origin)
    if parts.scheme == "https" and parts.hostname and parts.hostname != "localhost" and len(origin) <= 255:
        return f"https://{parts.netloc}"
    return None


@push_router.get("/push/config", summary="新消息通知的订阅公钥")
async def push_config(auth: Auth = Depends(get_current_user)):
    return SuccessResponse({"public_key": public_key()})


@push_router.post("/push/subscriptions", summary="本设备开启新消息通知")
async def subscribe(data: SubscriptionInput, request: Request, auth: Auth = Depends(get_current_user)):
    if not allowed_endpoint(data.endpoint):
        raise _error("不支持该浏览器的推送服务")
    if not _valid_keys(data.keys.p256dh, data.keys.auth):
        raise _error("订阅密钥格式不正确")
    now = datetime.now(timezone.utc)
    values = {
        "user_id": auth.user.id, "p256dh": data.keys.p256dh, "auth": data.keys.auth, "subject": _subject(request),
        "user_agent": (request.headers.get("user-agent") or "")[:255] or None,
        "failures": 0, "last_error": None, "updated_at": now,
    }
    await auth.session.execute(insert(ChatPushSubscription).values(endpoint=data.endpoint, **values).on_conflict_do_update(
        index_elements=[ChatPushSubscription.endpoint], set_=values,
    ))
    stale = (await auth.session.scalars(select(ChatPushSubscription.id).where(
        ChatPushSubscription.user_id == auth.user.id,
    ).order_by(ChatPushSubscription.updated_at.desc(), ChatPushSubscription.id.desc()).offset(SUBSCRIPTIONS_PER_USER))).all()
    if stale:
        await auth.session.execute(delete(ChatPushSubscription).where(ChatPushSubscription.id.in_(stale)))
    return SuccessResponse({"subscribed": True})


@push_router.post("/push/unsubscribe", summary="本设备关闭新消息通知")
async def unsubscribe(data: EndpointInput, auth: Auth = Depends(get_current_user)):
    if data.endpoint:
        await auth.session.execute(delete(ChatPushSubscription).where(
            ChatPushSubscription.endpoint == data.endpoint, ChatPushSubscription.user_id == auth.user.id,
        ))
    return SuccessResponse({"subscribed": False})


@push_router.post("/push/test", summary="给本设备发一条测试通知")
async def test_push(data: EndpointInput, auth: Auth = Depends(get_current_user)):
    statement = select(ChatPushSubscription).where(ChatPushSubscription.user_id == auth.user.id)
    if data.endpoint:
        statement = statement.where(ChatPushSubscription.endpoint == data.endpoint)
    subscriptions = list((await auth.session.scalars(statement)).all())
    if not subscriptions:
        raise _error("这台设备还没有开启新消息通知")
    total = (await ChatService.unread_total(auth.session, auth.user.id))["total"]
    payload = {
        "title": "新消息通知已开启", "body": "同事给你发消息时，会像这样提醒你", "tag": "chat-test",
        "url": "/chat", "badge": total,
    }
    result = await deliver([(item, payload) for item in subscriptions])
    if not result["sent"]:
        raise _error("推送服务暂时不可用，请稍后再试", 502)
    return SuccessResponse(result)
