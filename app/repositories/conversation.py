from datetime import datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, Message


class ConversationRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_or_create(self, session_id: str, user_id: str, title: str) -> Conversation:
        result = await self.db.execute(
            select(Conversation).where(
                Conversation.session_id == session_id, Conversation.user_id == user_id
            )
        )
        conversation = result.scalar_one_or_none()
        if conversation:
            return conversation
        conversation = Conversation(
            session_id=session_id,
            user_id=user_id,
            title=title[:255],
            profile={},
        )
        self.db.add(conversation)
        await self.db.flush()
        return conversation

    async def add_message(
        self,
        conversation: Conversation,
        role: str,
        content: str,
        *,
        intent: str | None = None,
        trace_id: str | None = None,
        citations: list | None = None,
        token_usage: dict | None = None,
    ) -> Message:
        message = Message(
            conversation_id=conversation.id,
            user_id=conversation.user_id,
            role=role,
            content=content,
            intent=intent,
            trace_id=trace_id,
            citations=citations or [],
            token_usage=token_usage or {},
        )
        self.db.add(message)
        await self.db.execute(
            update(Conversation)
            .where(Conversation.id == conversation.id)
            .values(last_message_at=datetime.now(timezone.utc))
        )
        await self.db.flush()
        return message

    async def history(
        self, session_id: str, user_id: str, limit: int = 20, before_id: int | None = None
    ) -> tuple[list[Message], int | None]:
        conversation_result = await self.db.execute(
            select(Conversation.id).where(
                Conversation.session_id == session_id, Conversation.user_id == user_id
            )
        )
        conversation_id = conversation_result.scalar_one_or_none()
        if conversation_id is None:
            return [], None
        query = select(Message).where(Message.conversation_id == conversation_id)
        if before_id is not None:
            query = query.where(Message.id < before_id)
        result = await self.db.execute(query.order_by(Message.id.desc()).limit(limit + 1))
        rows = list(result.scalars())
        has_more = len(rows) > limit
        rows = rows[:limit]
        next_cursor = rows[-1].id if has_more and rows else None
        return list(reversed(rows)), next_cursor

    async def update_memory(self, conversation_id: int, summary: str, profile: dict) -> None:
        await self.db.execute(
            update(Conversation)
            .where(Conversation.id == conversation_id)
            .values(summary=summary, profile=profile)
        )

    async def get_memory(self, session_id: str, user_id: str) -> tuple[str, dict] | None:
        result = await self.db.execute(
            select(Conversation).where(
                Conversation.session_id == session_id,
                Conversation.user_id == user_id,
            )
        )
        conversation = result.scalar_one_or_none()
        if conversation is None:
            return None
        return conversation.summary or "", dict(conversation.profile or {})
