from fastapi import APIRouter, BackgroundTasks, Depends, Path, Query

from app.core.dependencies import get_current_user
from app.modules.chat.bots import bot_router, dispatch_calls
from app.modules.chat.push import push_router, scheduler as push_scheduler
from app.modules.chat.schemas import (
    ContactInput, GroupCreate, GroupUpdate, MembersInput, MessageInput, ReadInput, TransferInput,
)
from app.modules.chat.service import ChatService
from app.schemas.system import Auth
from app.utils.response import SuccessResponse


router = APIRouter(tags=["员工聊天"])
router.include_router(bot_router)
router.include_router(push_router)


def _dispatch(background: BackgroundTasks, call_ids: list[int]) -> None:
    if call_ids:
        background.add_task(dispatch_calls, call_ids)


@router.get("/users", summary="搜索聊天员工")
async def search_chat_users(q: str = Query(default="", max_length=150), auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.search_users(auth.session, auth.user.id, q))


@router.get("/contacts", summary="查询单聊联系人")
async def list_chat_contacts(auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.contacts(auth.session, auth.user.id))


@router.post("/contacts", summary="添加聊天联系人")
async def add_chat_contact(data: ContactInput, auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.create_contact(auth.session, auth.user.id, data.user_id))


@router.get("/conversations", summary="查询会话列表（单聊和群聊）")
async def list_conversations(auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.conversations(auth.session, auth.user.id))


@router.post("/direct", summary="打开与某位员工的单聊")
async def open_direct(data: ContactInput, auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.open_direct(auth.session, auth.user.id, data.user_id))


@router.get("/unread", summary="未读消息总数")
async def unread_total(auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.unread_total(auth.session, auth.user.id))


@router.get("/conversations/{conversation_id}/messages", summary="查询聊天消息")
async def list_chat_messages(
    conversation_id: int = Path(gt=0),
    before_id: int | None = Query(default=None, gt=0),
    after_id: int | None = Query(default=None, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    auth: Auth = Depends(get_current_user),
):
    return SuccessResponse(await ChatService.messages(
        auth.session, auth.user.id, conversation_id, before_id, after_id, limit,
    ))


@router.post("/conversations/{conversation_id}/messages", summary="发送聊天消息")
async def send_chat_message(
    data: MessageInput,
    background: BackgroundTasks,
    conversation_id: int = Path(gt=0),
    auth: Auth = Depends(get_current_user),
):
    message, calls = await ChatService.send_message(auth.session, auth.user.id, conversation_id, data)
    _dispatch(background, calls)
    push_scheduler.notify(conversation_id, message["id"])
    return SuccessResponse(message)


@router.post("/conversations/{conversation_id}/read", summary="上报已读位置")
async def mark_read(data: ReadInput, conversation_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.mark_read(auth.session, auth.user.id, conversation_id, data.message_id))


@router.get("/conversations/{conversation_id}/members", summary="查询会话成员")
async def list_members(conversation_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.members(auth.session, auth.user.id, conversation_id))


@router.post("/groups", summary="创建群聊")
async def create_group(data: GroupCreate, auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.create_group(auth.session, auth.user.id, data))


@router.patch("/groups/{conversation_id}", summary="修改群名或群公告")
async def update_group(data: GroupUpdate, conversation_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.update_group(auth.session, auth.user.id, conversation_id, data))


@router.post("/groups/{conversation_id}/members", summary="邀请成员")
async def add_members(data: MembersInput, conversation_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.add_members(auth.session, auth.user.id, conversation_id, data.user_ids))


@router.delete("/groups/{conversation_id}/members/{user_id}", summary="移出成员或退出群聊")
async def remove_member(
    conversation_id: int = Path(gt=0), user_id: int = Path(gt=0), auth: Auth = Depends(get_current_user),
):
    return SuccessResponse(await ChatService.remove_member(auth.session, auth.user.id, conversation_id, user_id))


@router.post("/groups/{conversation_id}/transfer", summary="转让群主")
async def transfer_owner(data: TransferInput, conversation_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.transfer_owner(auth.session, auth.user.id, conversation_id, data.user_id))


@router.delete("/groups/{conversation_id}", summary="解散群聊")
async def dissolve_group(conversation_id: int = Path(gt=0), auth: Auth = Depends(get_current_user)):
    return SuccessResponse(await ChatService.dissolve(auth.session, auth.user.id, conversation_id))
