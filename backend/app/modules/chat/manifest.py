from app.modules.manifest import MenuDef, Migration, ModuleManifest


def _tables():
    from app.modules.chat.models import (
        ChatBot, ChatBotCall, ChatConversation, ChatMember, ChatMessage, ChatPushSubscription,
    )
    return ChatConversation, ChatMember, ChatBot, ChatMessage, ChatBotCall, ChatPushSubscription


def _upgrade_to_groups(session):
    from app.modules.chat.migrations import upgrade_to_groups
    upgrade_to_groups(session)


manifest = ModuleManifest(
    key="chat",
    name="员工聊天",
    router="app.modules.chat.router:router",
    prefix="/chat",
    tables=_tables,
    optional=False,
    version=2,
    migrations=(Migration(2, "群聊、未读与群机器人", _upgrade_to_groups),),
    # 聊天页面固定在导航中；这里只登记需要管理员单独授予的权限，目录不对应路由也不显示。
    menus=(
        MenuDef(key="root", name="员工聊天", type=1, icon="MessageOutlined", order=0, hidden=True),
        MenuDef(key="bot_outgoing", name="配置机器人外呼", type=3, parent="root", permission="chat:bot:outgoing"),
    ),
)
