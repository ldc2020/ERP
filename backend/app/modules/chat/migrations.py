"""聊天模块升级步骤。新实例直接按 models.py 建表，这里的 SQL 要与之保持一致。"""

from sqlalchemy import text
from sqlalchemy.orm import Session


def upgrade_to_groups(session: Session) -> None:
    """版本 2：群聊、成员表、未读位置和群机器人。

    chat_member、chat_bot、chat_bot_call 已由建表步骤创建；这里补齐旧表的新列，
    并为每个已有单聊补两条成员记录。已读位置设为当前最新消息，升级后不出现历史未读。
    """

    for statement in (
        "ALTER TABLE chat_conversation ADD COLUMN IF NOT EXISTS kind VARCHAR(8) NOT NULL DEFAULT 'direct'",
        "ALTER TABLE chat_conversation ADD COLUMN IF NOT EXISTS name VARCHAR(50)",
        'ALTER TABLE chat_conversation ADD COLUMN IF NOT EXISTS owner_id BIGINT REFERENCES "system_user" (id) ON DELETE SET NULL',
        "ALTER TABLE chat_conversation ADD COLUMN IF NOT EXISTS announcement TEXT",
        'ALTER TABLE chat_conversation ADD COLUMN IF NOT EXISTS creator_id BIGINT REFERENCES "system_user" (id) ON DELETE SET NULL',
        "ALTER TABLE chat_conversation ADD COLUMN IF NOT EXISTS client_id UUID",
        "ALTER TABLE chat_conversation ADD COLUMN IF NOT EXISTS dissolved_at TIMESTAMP WITH TIME ZONE",
        "ALTER TABLE chat_conversation ALTER COLUMN user_low_id DROP NOT NULL",
        "ALTER TABLE chat_conversation ALTER COLUMN user_high_id DROP NOT NULL",
        "ALTER TABLE chat_conversation DROP CONSTRAINT IF EXISTS ck_chat_conversation_ordered_users",
        """ALTER TABLE chat_conversation ADD CONSTRAINT ck_chat_conversation_kind CHECK (
            (kind = 'direct' AND user_low_id IS NOT NULL AND user_high_id IS NOT NULL AND user_low_id < user_high_id)
            OR (kind = 'group' AND user_low_id IS NULL AND user_high_id IS NULL))""",
        "ALTER TABLE chat_conversation ADD CONSTRAINT uq_chat_conversation_client UNIQUE (creator_id, client_id)",

        "ALTER TABLE chat_message ALTER COLUMN sender_id DROP NOT NULL",
        "ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS sender_type VARCHAR(8) NOT NULL DEFAULT 'user'",
        "ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS bot_id BIGINT REFERENCES chat_bot (id) ON DELETE SET NULL",
        "ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS bot_msg_id VARCHAR(64)",
        "ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS kind VARCHAR(10) NOT NULL DEFAULT 'text'",
        "ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS mentions JSONB NOT NULL DEFAULT '[]'::jsonb",
        "ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS reply_to_id BIGINT",
        "ALTER TABLE chat_message ADD COLUMN IF NOT EXISTS extra JSONB",
        """ALTER TABLE chat_message ADD CONSTRAINT ck_chat_message_sender CHECK (
            (sender_type = 'user' AND sender_id IS NOT NULL)
            OR (sender_type IN ('bot', 'system') AND sender_id IS NULL))""",
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_chat_message_bot_msg ON chat_message (bot_id, bot_msg_id) "
        "WHERE bot_msg_id IS NOT NULL",

        """INSERT INTO chat_member (conversation_id, user_id, role, visible_from_id, last_read_id, joined_at)
        SELECT c.id, u.user_id, 'member', 0,
               COALESCE((SELECT max(m.id) FROM chat_message m WHERE m.conversation_id = c.id), 0), c.created_at
        FROM chat_conversation c
        CROSS JOIN LATERAL (VALUES (c.user_low_id), (c.user_high_id)) AS u(user_id)
        WHERE c.kind = 'direct'
        ON CONFLICT ON CONSTRAINT uq_chat_member DO NOTHING""",
    ):
        session.execute(text(statement))
