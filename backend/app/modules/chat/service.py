from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import and_, case, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.exceptions import CustomException
from app.models.system import UserModel
from app.modules.chat.models import ChatBot, ChatBotCall, ChatConversation, ChatMember, ChatMessage
from app.modules.chat.schemas import GROUP_LIMIT, GroupCreate, GroupUpdate, MessageInput


def _error(message: str, code: int = 400) -> CustomException:
    return CustomException(msg=message, code=code, status_code=code)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _display(user) -> str:
    return user.name or user.username


def _membership(user_id: int):
    return or_(ChatConversation.user_low_id == user_id, ChatConversation.user_high_id == user_id)


def _user_brief(row) -> dict:
    return {"id": row.id, "username": row.username, "name": row.name, "avatar": row.avatar}


async def _users(session: AsyncSession, ids) -> dict[int, object]:
    ids = {item for item in ids if item}
    if not ids:
        return {}
    rows = await session.execute(select(
        UserModel.id, UserModel.username, UserModel.name, UserModel.avatar, UserModel.available,
    ).where(UserModel.id.in_(ids)))
    return {row.id: row for row in rows}


async def serialize_messages(session: AsyncSession, messages: list[ChatMessage]) -> list[dict]:
    """消息附带发送人的显示信息，群里离开的成员和已删除的机器人也能显示名字。"""

    users = await _users(session, (message.sender_id for message in messages))
    bot_ids = {message.bot_id for message in messages if message.bot_id}
    bots = {}
    if bot_ids:
        rows = await session.execute(select(ChatBot.id, ChatBot.name, ChatBot.avatar).where(ChatBot.id.in_(bot_ids)))
        bots = {row.id: row for row in rows}
    result = []
    for message in messages:
        sender = None
        if message.sender_id in users:
            sender = _user_brief(users[message.sender_id])
        elif message.bot_id in bots:
            bot = bots[message.bot_id]
            sender = {"id": bot.id, "name": bot.name, "avatar": bot.avatar, "bot": True}
        result.append({
            "id": message.id,
            "sender_id": message.sender_id,
            "sender_type": message.sender_type,
            "bot_id": message.bot_id,
            "sender": sender,
            "kind": message.kind,
            "content": message.content,
            "mentions": message.mentions or [],
            "reply_to_id": message.reply_to_id,
            "extra": message.extra,
            "created_at": message.created_at.isoformat(),
            "client_id": str(message.client_id),
        })
    return result


class ChatService:
    # ------------------------------------------------------------------ 员工与单聊

    @staticmethod
    async def search_users(session: AsyncSession, user_id: int, query: str) -> list[dict]:
        query = query.strip()
        if not query:
            return []
        is_contact = exists().where(
            ChatConversation.kind == "direct", _membership(user_id),
            or_(ChatConversation.user_low_id == UserModel.id, ChatConversation.user_high_id == UserModel.id),
        )
        rows = await session.execute(select(
            UserModel.id, UserModel.username, UserModel.name, UserModel.avatar, is_contact.label("is_contact"),
        ).where(
            UserModel.available.is_(True), UserModel.id != user_id,
            or_(UserModel.username.icontains(query, autoescape=True), UserModel.name.icontains(query, autoescape=True)),
        ).order_by(UserModel.username, UserModel.id).limit(20))
        return [dict(row) for row in rows.mappings()]

    @staticmethod
    async def contacts(session: AsyncSession, user_id: int, conversation_id: int | None = None) -> list[dict]:
        """单聊联系人（兼容第一版接口）。"""

        peer_id = case(
            (ChatConversation.user_low_id == user_id, ChatConversation.user_high_id),
            else_=ChatConversation.user_low_id,
        )
        latest_id = select(ChatMessage.id).where(
            ChatMessage.conversation_id == ChatConversation.id,
        ).order_by(ChatMessage.id.desc()).limit(1).correlate(ChatConversation).scalar_subquery()
        statement = select(
            ChatConversation.id, UserModel.id.label("user_id"), UserModel.username,
            UserModel.name, UserModel.avatar, UserModel.available,
            ChatMessage.id.label("message_id"), ChatMessage.sender_id, ChatMessage.content, ChatMessage.created_at,
        ).join(UserModel, UserModel.id == peer_id).outerjoin(ChatMessage, ChatMessage.id == latest_id).where(
            ChatConversation.kind == "direct", _membership(user_id),
        ).order_by(ChatMessage.id.desc().nulls_last(), ChatConversation.id.desc())
        if conversation_id is not None:
            statement = statement.where(ChatConversation.id == conversation_id)
        rows = await session.execute(statement)
        return [{
            "id": row.id,
            "user": {
                "id": row.user_id, "username": row.username, "name": row.name,
                "avatar": row.avatar, "available": row.available,
            },
            "last_message": {
                "id": row.message_id, "sender_id": row.sender_id, "content": row.content,
                "created_at": row.created_at.isoformat(),
            } if row.message_id is not None else None,
        } for row in rows]

    @staticmethod
    async def create_contact(session: AsyncSession, user_id: int, peer_id: int) -> dict:
        conversation_id = await ChatService._direct(session, user_id, peer_id)
        return (await ChatService.contacts(session, user_id, conversation_id))[0]

    @staticmethod
    async def open_direct(session: AsyncSession, user_id: int, peer_id: int) -> dict:
        conversation_id = await ChatService._direct(session, user_id, peer_id)
        return (await ChatService.conversations(session, user_id, conversation_id))[0]

    @staticmethod
    async def _direct(session: AsyncSession, user_id: int, peer_id: int) -> int:
        if peer_id == user_id:
            raise _error("不能添加自己为联系人")
        peer = (await session.execute(select(UserModel.id, UserModel.available).where(
            UserModel.id == peer_id,
        ).with_for_update(read=True))).one_or_none()
        if peer is None:
            raise _error("员工不存在", 404)
        if not peer.available:
            raise _error("该员工已停用")
        low, high = sorted((user_id, peer_id))
        statement = insert(ChatConversation).values(kind="direct", user_low_id=low, user_high_id=high)
        await session.execute(statement.on_conflict_do_nothing(constraint="uq_chat_conversation_users"))
        conversation_id = await session.scalar(select(ChatConversation.id).where(
            ChatConversation.user_low_id == low, ChatConversation.user_high_id == high,
        ))
        await session.execute(insert(ChatMember).values([
            {"conversation_id": conversation_id, "user_id": member, "role": "member"} for member in (low, high)
        ]).on_conflict_do_nothing(constraint="uq_chat_member"))
        return conversation_id

    # ------------------------------------------------------------------ 会话列表与未读

    @staticmethod
    async def conversations(session: AsyncSession, user_id: int, conversation_id: int | None = None) -> list[dict]:
        member = ChatMember
        others = aliased(ChatMember)
        peer = aliased(UserModel)
        floor = func.greatest(member.visible_from_id, member.last_read_id)
        latest_id = select(func.max(ChatMessage.id)).where(
            ChatMessage.conversation_id == ChatConversation.id, ChatMessage.id > member.visible_from_id,
        ).correlate(ChatConversation, member).scalar_subquery()
        unread = select(func.count()).select_from(ChatMessage).where(
            ChatMessage.conversation_id == ChatConversation.id, ChatMessage.id > floor,
        ).correlate(ChatConversation, member).scalar_subquery()
        mentioned = exists().where(
            ChatMessage.conversation_id == ChatConversation.id, ChatMessage.id > floor,
            or_(
                ChatMessage.mentions.contains([{"type": "user", "id": user_id}]),
                ChatMessage.mentions.contains([{"type": "all"}]),
            ),
        ).correlate(ChatConversation, member)
        member_count = select(func.count()).select_from(others).where(
            others.conversation_id == ChatConversation.id, others.left_at.is_(None),
        ).correlate(ChatConversation).scalar_subquery()
        peer_id = case(
            (ChatConversation.user_low_id == user_id, ChatConversation.user_high_id),
            else_=ChatConversation.user_low_id,
        )
        statement = select(
            ChatConversation, member.role, member.last_read_id,
            latest_id.label("latest_id"), unread.label("unread"), mentioned.label("mentioned"),
            member_count.label("member_count"),
            peer.id.label("peer_id"), peer.username.label("peer_username"), peer.name.label("peer_name"),
            peer.avatar.label("peer_avatar"), peer.available.label("peer_available"),
        ).join(member, and_(
            member.conversation_id == ChatConversation.id, member.user_id == user_id, member.left_at.is_(None),
        )).outerjoin(peer, peer.id == peer_id).order_by(
            latest_id.desc().nulls_last(), ChatConversation.id.desc(),
        )
        if conversation_id is not None:
            statement = statement.where(ChatConversation.id == conversation_id)
        rows = (await session.execute(statement)).all()
        latest_ids = [row.latest_id for row in rows if row.latest_id]
        latest = {}
        if latest_ids:
            messages = list((await session.scalars(select(ChatMessage).where(ChatMessage.id.in_(latest_ids)))).all())
            latest = {item["id"]: item for item in await serialize_messages(session, messages)}
        result = []
        for row in rows:
            conversation = row.ChatConversation
            direct = conversation.kind == "direct"
            peer_data = {
                "id": row.peer_id, "username": row.peer_username, "name": row.peer_name,
                "avatar": row.peer_avatar, "available": row.peer_available,
            } if direct else None
            result.append({
                "id": conversation.id,
                "kind": conversation.kind,
                "name": (row.peer_name or row.peer_username) if direct else conversation.name,
                "peer": peer_data,
                "owner_id": conversation.owner_id,
                "role": row.role,
                "announcement": conversation.announcement,
                "dissolved": conversation.dissolved_at is not None,
                "member_count": row.member_count,
                "last_message": latest.get(row.latest_id),
                "last_read_id": row.last_read_id,
                "unread_count": row.unread,
                "mentioned_me": bool(row.mentioned),
            })
        return result

    @staticmethod
    async def unread_total(session: AsyncSession, user_id: int) -> dict:
        total = await session.scalar(select(func.count()).select_from(ChatMessage).join(ChatMember, and_(
            ChatMember.conversation_id == ChatMessage.conversation_id,
            ChatMember.user_id == user_id, ChatMember.left_at.is_(None),
        )).where(ChatMessage.id > func.greatest(ChatMember.visible_from_id, ChatMember.last_read_id)))
        return {"total": total or 0}

    @staticmethod
    async def mark_read(session: AsyncSession, user_id: int, conversation_id: int, message_id: int) -> dict:
        _, member = await ChatService._member(session, user_id, conversation_id)
        latest = await session.scalar(select(func.max(ChatMessage.id)).where(
            ChatMessage.conversation_id == conversation_id,
        )) or 0
        target = min(message_id, latest)
        last_read_id = await session.scalar(update(ChatMember).where(ChatMember.id == member.id).values(
            last_read_id=func.greatest(ChatMember.last_read_id, target),
        ).returning(ChatMember.last_read_id).execution_options(synchronize_session=False))
        return {"last_read_id": last_read_id}

    # ------------------------------------------------------------------ 消息

    @staticmethod
    async def _member(
        session: AsyncSession, user_id: int, conversation_id: int, lock: bool = False,
    ) -> tuple[ChatConversation, ChatMember]:
        statement = select(ChatConversation, ChatMember).join(ChatMember, and_(
            ChatMember.conversation_id == ChatConversation.id, ChatMember.user_id == user_id,
        )).where(ChatConversation.id == conversation_id, ChatMember.left_at.is_(None))
        if lock:
            statement = statement.with_for_update(of=ChatConversation)
        row = (await session.execute(statement)).one_or_none()
        if row is None:
            raise _error("会话不存在", 404)
        return row.ChatConversation, row.ChatMember

    @staticmethod
    async def messages(
        session: AsyncSession, user_id: int, conversation_id: int,
        before_id: int | None = None, after_id: int | None = None, limit: int = 50,
    ) -> dict:
        _, member = await ChatService._member(session, user_id, conversation_id)
        if before_id is not None and after_id is not None:
            raise _error("before_id 和 after_id 不能同时使用")
        statement = select(ChatMessage).where(
            ChatMessage.conversation_id == conversation_id, ChatMessage.id > member.visible_from_id,
        )
        if before_id is not None:
            statement = statement.where(ChatMessage.id < before_id)
        if after_id is not None:
            statement = statement.where(ChatMessage.id > after_id).order_by(ChatMessage.id)
        else:
            statement = statement.order_by(ChatMessage.id.desc())
        messages = list((await session.scalars(statement.limit(limit + 1))).all())
        has_more = len(messages) > limit
        messages = messages[:limit]
        if after_id is None:
            messages.reverse()
        return {"items": await serialize_messages(session, messages), "has_more": has_more}

    @staticmethod
    async def send_message(
        session: AsyncSession, user_id: int, conversation_id: int, data: MessageInput,
    ) -> tuple[dict, list[int]]:
        """返回消息和需要外呼的机器人调用记录 ID（由路由在响应后发出）。"""

        # Hold this lock through the request transaction: IDs within a conversation
        # become visible in order, so polling after_id cannot skip a late commit.
        conversation, member = await ChatService._member(session, user_id, conversation_id, lock=True)
        existing = await session.scalar(select(ChatMessage).where(
            ChatMessage.conversation_id == conversation_id,
            ChatMessage.sender_id == user_id, ChatMessage.client_id == data.client_id,
        ))
        if existing is not None:
            return (await serialize_messages(session, [existing]))[0], []
        if conversation.dissolved_at is not None:
            raise _error("群聊已解散，不能再发送消息")
        if conversation.kind == "direct":
            peer_id = conversation.user_high_id if conversation.user_low_id == user_id else conversation.user_low_id
            peer = (await session.execute(select(UserModel.available).where(
                UserModel.id == peer_id,
            ).with_for_update(read=True))).one_or_none()
            if peer is None or not peer.available:
                raise _error("对方账号已停用，无法发送新消息")
        mentions = await ChatService._mentions(session, conversation, member, data)
        if data.reply_to_id is not None:
            visible = await session.scalar(select(ChatMessage.id).where(
                ChatMessage.id == data.reply_to_id, ChatMessage.conversation_id == conversation_id,
                ChatMessage.id > member.visible_from_id,
            ))
            if visible is None:
                raise _error("引用的消息不存在")
        message = ChatMessage(
            conversation_id=conversation_id, sender_id=user_id, sender_type="user", kind="text",
            client_id=data.client_id, content=data.content, mentions=mentions, reply_to_id=data.reply_to_id,
        )
        session.add(message)
        await session.flush()
        member.last_read_id = max(member.last_read_id, message.id)
        calls = await ChatService._queue_bot_calls(session, conversation_id, message, mentions)
        await session.flush()
        return (await serialize_messages(session, [message]))[0], calls

    @staticmethod
    async def _mentions(
        session: AsyncSession, conversation: ChatConversation, member: ChatMember, data: MessageInput,
    ) -> list[dict]:
        result, seen = [], set()
        for mention in data.mentions:
            key = (mention.type, mention.id)
            if key in seen:
                continue
            seen.add(key)
            if mention.type == "all":
                if conversation.kind != "group" or member.role != "owner":
                    raise _error("只有群主可以 @所有人")
                result.append({"type": "all"})
            elif mention.type == "user":
                found = await session.scalar(select(ChatMember.id).where(
                    ChatMember.conversation_id == conversation.id, ChatMember.user_id == mention.id,
                    ChatMember.left_at.is_(None),
                ))
                if found is None:
                    raise _error("只能 @ 本会话的成员")
                result.append({"type": "user", "id": mention.id})
            else:
                found = await session.scalar(select(ChatBot.id).where(
                    ChatBot.id == mention.id, ChatBot.conversation_id == conversation.id, ChatBot.deleted_at.is_(None),
                ))
                if found is None:
                    raise _error("机器人不在本群")
                result.append({"type": "bot", "id": mention.id})
        return result

    @staticmethod
    async def _queue_bot_calls(
        session: AsyncSession, conversation_id: int, message: ChatMessage, mentions: list[dict],
    ) -> list[int]:
        bot_ids = [item["id"] for item in mentions if item["type"] == "bot"]
        if not bot_ids:
            return []
        bots = (await session.scalars(select(ChatBot.id).where(
            ChatBot.id.in_(bot_ids), ChatBot.conversation_id == conversation_id, ChatBot.deleted_at.is_(None),
            ChatBot.outgoing_enabled.is_(True), ChatBot.outgoing_url.is_not(None),
        ))).all()
        calls = [ChatBotCall(call_id=uuid4(), bot_id=bot_id, message_id=message.id, status="pending") for bot_id in bots]
        session.add_all(calls)
        await session.flush()
        return [call.id for call in calls]

    @staticmethod
    async def system_message(
        session: AsyncSession, conversation_id: int, content: str, actor_id: int | None = None, extra: dict | None = None,
    ) -> ChatMessage:
        message = ChatMessage(
            conversation_id=conversation_id, sender_id=None, sender_type="system", kind="system",
            client_id=uuid4(), content=content[:4000], mentions=[], extra=extra,
        )
        session.add(message)
        await session.flush()
        if actor_id is not None:
            await session.execute(update(ChatMember).where(
                ChatMember.conversation_id == conversation_id, ChatMember.user_id == actor_id,
                ChatMember.left_at.is_(None),
            ).values(last_read_id=func.greatest(ChatMember.last_read_id, message.id)).execution_options(
                synchronize_session=False,
            ))
        return message

    # ------------------------------------------------------------------ 群聊

    @staticmethod
    async def _available_users(session: AsyncSession, user_ids, exclude: int) -> list:
        ids = list(dict.fromkeys(item for item in user_ids if item != exclude))
        if not ids:
            raise _error("请至少选择一位同事")
        users = await _users(session, ids)
        missing = [item for item in ids if item not in users]
        if missing:
            raise _error("员工不存在", 404)
        disabled = [_display(users[item]) for item in ids if not users[item].available]
        if disabled:
            raise _error(f"{'、'.join(disabled)} 已停用，不能加入群聊")
        return [users[item] for item in ids]

    @staticmethod
    async def _group(
        session: AsyncSession, user_id: int, conversation_id: int, owner: bool = False, open_only: bool = True,
    ) -> tuple[ChatConversation, ChatMember]:
        conversation, member = await ChatService._member(session, user_id, conversation_id, lock=True)
        if conversation.kind != "group":
            raise _error("这不是群聊")
        if open_only and conversation.dissolved_at is not None:
            raise _error("群聊已解散")
        if owner and member.role != "owner":
            raise _error("只有群主可以进行此操作", 403)
        return conversation, member

    @staticmethod
    async def _active_count(session: AsyncSession, conversation_id: int) -> int:
        return await session.scalar(select(func.count()).select_from(ChatMember).where(
            ChatMember.conversation_id == conversation_id, ChatMember.left_at.is_(None),
        ))

    @staticmethod
    async def create_group(session: AsyncSession, user_id: int, data: GroupCreate) -> dict:
        existing = await session.scalar(select(ChatConversation.id).where(
            ChatConversation.creator_id == user_id, ChatConversation.client_id == data.client_id,
        ))
        if existing is not None:
            return (await ChatService.conversations(session, user_id, existing))[0]
        creator = (await _users(session, [user_id]))[user_id]
        members = await ChatService._available_users(session, data.user_ids, exclude=user_id)
        if len(members) + 1 > GROUP_LIMIT:
            raise _error(f"群成员最多 {GROUP_LIMIT} 人")
        name = (data.name or "").strip() or "、".join(_display(user) for user in [creator, *members][:3])[:30]
        statement = insert(ChatConversation).values(
            kind="group", name=name, owner_id=user_id, creator_id=user_id, client_id=data.client_id,
        ).on_conflict_do_nothing(constraint="uq_chat_conversation_client").returning(ChatConversation.id)
        conversation_id = await session.scalar(statement)
        if conversation_id is None:  # 同一请求并发重试，另一请求已建好
            conversation_id = await session.scalar(select(ChatConversation.id).where(
                ChatConversation.creator_id == user_id, ChatConversation.client_id == data.client_id,
            ))
            return (await ChatService.conversations(session, user_id, conversation_id))[0]
        session.add(ChatMember(conversation_id=conversation_id, user_id=user_id, role="owner"))
        session.add_all(ChatMember(conversation_id=conversation_id, user_id=user.id, role="member") for user in members)
        await session.flush()
        await ChatService.system_message(
            session, conversation_id,
            f"{_display(creator)} 创建了群聊，邀请 {'、'.join(_display(user) for user in members)} 加入",
            actor_id=user_id, extra={"event": "create", "actor": user_id, "users": [user.id for user in members]},
        )
        return (await ChatService.conversations(session, user_id, conversation_id))[0]

    @staticmethod
    async def update_group(session: AsyncSession, user_id: int, conversation_id: int, data: GroupUpdate) -> dict:
        conversation, _ = await ChatService._group(session, user_id, conversation_id, owner=True)
        actor = _display((await _users(session, [user_id]))[user_id])
        if data.name is not None and data.name != conversation.name:
            conversation.name = data.name
            await ChatService.system_message(
                session, conversation_id, f"{actor} 将群名改为「{data.name}」", actor_id=user_id,
                extra={"event": "rename", "actor": user_id},
            )
        if data.announcement is not None and data.announcement.strip() != (conversation.announcement or ""):
            conversation.announcement = data.announcement.strip() or None
            await ChatService.system_message(
                session, conversation_id,
                f"{actor} 更新了群公告：{data.announcement.strip()}" if data.announcement.strip() else f"{actor} 清空了群公告",
                actor_id=user_id, extra={"event": "announcement", "actor": user_id},
            )
        await session.flush()
        return (await ChatService.conversations(session, user_id, conversation_id))[0]

    @staticmethod
    async def add_members(session: AsyncSession, user_id: int, conversation_id: int, user_ids: list[int]) -> dict:
        await ChatService._group(session, user_id, conversation_id)
        users = await ChatService._available_users(session, user_ids, exclude=user_id)
        rows = {row.user_id: row for row in await session.scalars(select(ChatMember).where(
            ChatMember.conversation_id == conversation_id, ChatMember.user_id.in_([user.id for user in users]),
        ))}
        joining = [user for user in users if user.id not in rows or rows[user.id].left_at is not None]
        if not joining:
            return (await ChatService.conversations(session, user_id, conversation_id))[0]
        if await ChatService._active_count(session, conversation_id) + len(joining) > GROUP_LIMIT:
            raise _error(f"群成员最多 {GROUP_LIMIT} 人")
        # 新成员从这条邀请提示开始可见，看不到入群之前的消息。
        latest = await session.scalar(select(func.max(ChatMessage.id)).where(
            ChatMessage.conversation_id == conversation_id,
        )) or 0
        for user in joining:
            row = rows.get(user.id)
            if row is None:
                session.add(ChatMember(
                    conversation_id=conversation_id, user_id=user.id, role="member",
                    visible_from_id=latest, last_read_id=latest,
                ))
            else:
                row.left_at, row.role, row.joined_at = None, "member", _now()
                row.visible_from_id = row.last_read_id = latest
        await session.flush()
        actor = _display((await _users(session, [user_id]))[user_id])
        await ChatService.system_message(
            session, conversation_id, f"{actor} 邀请 {'、'.join(_display(user) for user in joining)} 加入群聊",
            actor_id=user_id, extra={"event": "invite", "actor": user_id, "users": [user.id for user in joining]},
        )
        return (await ChatService.conversations(session, user_id, conversation_id))[0]

    @staticmethod
    async def remove_member(session: AsyncSession, user_id: int, conversation_id: int, target_id: int) -> dict:
        leaving = target_id == user_id
        conversation, member = await ChatService._group(session, user_id, conversation_id, owner=not leaving)
        if leaving:
            target = member
            if member.role == "owner" and await ChatService._active_count(session, conversation_id) > 1:
                raise _error("群主需要先转让群主才能退出")
        else:
            target = await session.scalar(select(ChatMember).where(
                ChatMember.conversation_id == conversation_id, ChatMember.user_id == target_id,
                ChatMember.left_at.is_(None),
            ))
            if target is None:
                raise _error("该员工不在群里", 404)
        target.left_at = _now()
        await session.flush()
        names = await _users(session, [user_id, target_id])
        if leaving:
            await ChatService.system_message(
                session, conversation_id, f"{_display(names[user_id])} 退出了群聊",
                extra={"event": "leave", "actor": user_id},
            )
            if member.role == "owner":  # 最后一位成员（群主）退出，群聊随之解散
                conversation.dissolved_at = _now()
            return {"left": True}
        await ChatService.system_message(
            session, conversation_id, f"{_display(names[user_id])} 将 {_display(names[target_id])} 移出群聊",
            actor_id=user_id, extra={"event": "remove", "actor": user_id, "users": [target_id]},
        )
        return (await ChatService.conversations(session, user_id, conversation_id))[0]

    @staticmethod
    async def transfer_owner(session: AsyncSession, user_id: int, conversation_id: int, target_id: int) -> dict:
        conversation, member = await ChatService._group(session, user_id, conversation_id, owner=True)
        if target_id == user_id:
            raise _error("你已经是群主")
        target = await session.scalar(select(ChatMember).where(
            ChatMember.conversation_id == conversation_id, ChatMember.user_id == target_id,
            ChatMember.left_at.is_(None),
        ))
        if target is None:
            raise _error("该员工不在群里", 404)
        member.role, target.role, conversation.owner_id = "member", "owner", target_id
        await session.flush()
        names = await _users(session, [user_id, target_id])
        await ChatService.system_message(
            session, conversation_id, f"{_display(names[user_id])} 将群主转让给 {_display(names[target_id])}",
            actor_id=user_id, extra={"event": "transfer", "actor": user_id, "users": [target_id]},
        )
        return (await ChatService.conversations(session, user_id, conversation_id))[0]

    @staticmethod
    async def dissolve(session: AsyncSession, user_id: int, conversation_id: int) -> dict:
        conversation, _ = await ChatService._group(session, user_id, conversation_id, owner=True)
        conversation.dissolved_at = _now()
        actor = _display((await _users(session, [user_id]))[user_id])
        await ChatService.system_message(
            session, conversation_id, f"{actor} 解散了群聊", actor_id=user_id,
            extra={"event": "dissolve", "actor": user_id},
        )
        return (await ChatService.conversations(session, user_id, conversation_id))[0]

    @staticmethod
    async def members(session: AsyncSession, user_id: int, conversation_id: int) -> list[dict]:
        await ChatService._member(session, user_id, conversation_id)
        rows = await session.execute(select(
            UserModel.id, UserModel.username, UserModel.name, UserModel.avatar, UserModel.available,
            ChatMember.role, ChatMember.joined_at,
        ).join(ChatMember, ChatMember.user_id == UserModel.id).where(
            ChatMember.conversation_id == conversation_id, ChatMember.left_at.is_(None),
        ).order_by(case((ChatMember.role == "owner", 0), else_=1), ChatMember.joined_at, ChatMember.id))
        return [{
            **_user_brief(row), "available": row.available, "role": row.role, "joined_at": row.joined_at.isoformat(),
        } for row in rows]
