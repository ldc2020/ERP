from app.modules.manifest import ModuleManifest


def _tables():
    from app.modules.chat.models import ChatConversation, ChatMessage
    return ChatConversation, ChatMessage


manifest = ModuleManifest(
    key="chat",
    name="员工聊天",
    router="app.modules.chat.router:router",
    prefix="/chat",
    tables=_tables,
    optional=False,
)
