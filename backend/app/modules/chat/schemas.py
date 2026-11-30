from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator


GROUP_LIMIT = 200


def _nonblank(value: str) -> str:
    if not value.strip():
        raise ValueError("内容不能为空")
    return value


class ContactInput(BaseModel):
    user_id: int = Field(gt=0)


class Mention(BaseModel):
    type: Literal["user", "bot", "all"]
    id: Optional[int] = Field(default=None, gt=0)

    @model_validator(mode="after")
    def id_matches_type(self):
        if (self.type == "all") != (self.id is None):
            raise ValueError("@所有人 不带 id，@成员或机器人必须带 id")
        return self


class MessageInput(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    client_id: UUID
    mentions: list[Mention] = Field(default_factory=list, max_length=50)
    reply_to_id: Optional[int] = Field(default=None, gt=0)

    @field_validator("content")
    @classmethod
    def nonblank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("消息不能为空")
        return value


class GroupCreate(BaseModel):
    name: Optional[str] = Field(default=None, max_length=30)
    user_ids: list[int] = Field(min_length=1, max_length=GROUP_LIMIT - 1)
    client_id: UUID


class GroupUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=30)
    announcement: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("name")
    @classmethod
    def nonblank_name(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else _nonblank(value).strip()


class MembersInput(BaseModel):
    user_ids: list[int] = Field(min_length=1, max_length=GROUP_LIMIT - 1)


class TransferInput(BaseModel):
    user_id: int = Field(gt=0)


class ReadInput(BaseModel):
    message_id: int = Field(ge=0)


class MessageOut(BaseModel):
    id: int
    sender_id: Optional[int]
    sender_type: str
    kind: str
    content: str
    mentions: list
    reply_to_id: Optional[int]
    created_at: datetime
    client_id: UUID
