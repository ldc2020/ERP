from sqlalchemy import (
    BIGINT, Boolean, CheckConstraint, Column, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint,
    func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID

from app.models.base import Model


class ChatConversation(Model):
    """单聊用有序的两位员工唯一确定；群聊由成员表维护参与者。"""

    __tablename__ = "chat_conversation"
    __table_args__ = (
        CheckConstraint(
            "(kind = 'direct' AND user_low_id IS NOT NULL AND user_high_id IS NOT NULL AND user_low_id < user_high_id)"
            " OR (kind = 'group' AND user_low_id IS NULL AND user_high_id IS NULL)",
            name="ck_chat_conversation_kind",
        ),
        UniqueConstraint("user_low_id", "user_high_id", name="uq_chat_conversation_users"),
        UniqueConstraint("creator_id", "client_id", name="uq_chat_conversation_client"),
    )

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    kind = Column(String(8), nullable=False, server_default=text("'direct'"))
    user_low_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="CASCADE"), nullable=True, index=True)
    user_high_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="CASCADE"), nullable=True, index=True)
    name = Column(String(50), nullable=True)
    owner_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True)
    announcement = Column(Text, nullable=True)
    creator_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True)
    client_id = Column(UUID(as_uuid=True), nullable=True)
    dissolved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ChatMember(Model):
    """会话成员。left_at 非空表示已退出或被移出；只能看到 id 大于 visible_from_id 的消息。"""

    __tablename__ = "chat_member"
    __table_args__ = (
        UniqueConstraint("conversation_id", "user_id", name="uq_chat_member"),
        CheckConstraint("role IN ('owner', 'member')", name="ck_chat_member_role"),
    )

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    conversation_id = Column(BIGINT, ForeignKey("chat_conversation.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(8), nullable=False, server_default=text("'member'"))
    visible_from_id = Column(BIGINT, nullable=False, server_default=text("0"))
    last_read_id = Column(BIGINT, nullable=False, server_default=text("0"))
    joined_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    left_at = Column(DateTime(timezone=True), nullable=True)


class ChatBot(Model):
    """群机器人。入站地址只保存令牌的哈希；删除为软删除，历史消息仍能显示机器人名称。"""

    __tablename__ = "chat_bot"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    conversation_id = Column(BIGINT, ForeignKey("chat_conversation.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(30), nullable=False)
    avatar = Column(String(255), nullable=True)
    description = Column(String(200), nullable=True)
    token_hash = Column(String(64), nullable=False, unique=True)
    secret = Column(String(64), nullable=False)
    sign_required = Column(Boolean, nullable=False, server_default=text("false"))
    outgoing_url = Column(String(500), nullable=True)
    outgoing_enabled = Column(Boolean, nullable=False, server_default=text("false"))
    created_by = Column(BIGINT, ForeignKey("system_user.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    deleted_at = Column(DateTime(timezone=True), nullable=True)


class ChatMessage(Model):
    __tablename__ = "chat_message"
    __table_args__ = (
        UniqueConstraint("conversation_id", "sender_id", "client_id", name="uq_chat_message_client"),
        CheckConstraint("char_length(btrim(content)) BETWEEN 1 AND 4000", name="ck_chat_message_content"),
        CheckConstraint(
            "(sender_type = 'user' AND sender_id IS NOT NULL) OR (sender_type IN ('bot', 'system') AND sender_id IS NULL)",
            name="ck_chat_message_sender",
        ),
        Index("ix_chat_message_conversation_id_id", "conversation_id", "id"),
        Index(
            "uq_chat_message_bot_msg", "bot_id", "bot_msg_id", unique=True,
            postgresql_where=text("bot_msg_id IS NOT NULL"),
        ),
    )

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    conversation_id = Column(BIGINT, ForeignKey("chat_conversation.id", ondelete="CASCADE"), nullable=False)
    sender_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="CASCADE"), nullable=True)
    sender_type = Column(String(8), nullable=False, server_default=text("'user'"))
    bot_id = Column(BIGINT, ForeignKey("chat_bot.id", ondelete="SET NULL"), nullable=True)
    bot_msg_id = Column(String(64), nullable=True)
    client_id = Column(UUID(as_uuid=True), nullable=False)
    kind = Column(String(10), nullable=False, server_default=text("'text'"))
    content = Column(Text, nullable=False)
    mentions = Column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    reply_to_id = Column(BIGINT, nullable=True)
    extra = Column(JSONB, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ChatBotCall(Model):
    """机器人外呼记录：与触发消息同一事务写入，响应后由后台任务发出。"""

    __tablename__ = "chat_bot_call"
    __table_args__ = (Index("ix_chat_bot_call_bot_id_id", "bot_id", "id"),)

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    call_id = Column(UUID(as_uuid=True), nullable=False, unique=True)
    bot_id = Column(BIGINT, ForeignKey("chat_bot.id", ondelete="CASCADE"), nullable=False)
    message_id = Column(BIGINT, ForeignKey("chat_message.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(10), nullable=False, server_default=text("'pending'"))
    http_status = Column(Integer, nullable=True)
    latency_ms = Column(Integer, nullable=True)
    error = Column(String(500), nullable=True)
    reply_message_id = Column(BIGINT, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    finished_at = Column(DateTime(timezone=True), nullable=True)


class ChatPushSubscription(Model):
    """手机主屏幕 App 或浏览器的 Web Push 订阅。同一设备换账号登录时改绑到新账号。"""

    __tablename__ = "chat_push_subscription"

    id = Column(BIGINT, primary_key=True, autoincrement=True)
    user_id = Column(BIGINT, ForeignKey("system_user.id", ondelete="CASCADE"), nullable=False, index=True)
    endpoint = Column(String(1000), nullable=False, unique=True)
    p256dh = Column(String(200), nullable=False)
    auth = Column(String(100), nullable=False)
    # VAPID 声明里的联系地址，取订阅时的站点地址
    subject = Column(String(255), nullable=True)
    user_agent = Column(String(255), nullable=True)
    failures = Column(Integer, nullable=False, server_default=text("0"))
    last_error = Column(String(200), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
