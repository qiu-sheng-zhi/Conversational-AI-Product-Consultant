from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.config import Settings
from app.graph.workflow import AdvisorWorkflow
from app.schemas.chat import IntentResult
from app.services.cache import SessionCache
from app.services.llm import LLMService


class FakeLLM:
    def __init__(self) -> None:
        self.summary_calls: list[tuple[str, list[dict]]] = []

    async def summarize(self, previous: str, messages: list[dict]) -> str:
        self.summary_calls.append((previous, messages))
        return f"summary-{len(self.summary_calls)}"


class FakeConversations:
    def __init__(self) -> None:
        self.memories: list[tuple[str, dict]] = []

    async def get_or_create(self, session_id: str, user_id: str, title: str):
        return SimpleNamespace(id=1)

    async def add_message(self, *args, **kwargs) -> None:
        return None

    async def update_memory(self, conversation_id: int, summary: str, profile: dict) -> None:
        self.memories.append((summary, profile))


@pytest.mark.asyncio
async def test_memory_rotates_summary_every_sixteen_messages() -> None:
    settings = Settings(
        llm_provider="local",
        memory_window_size=8,
        summary_trigger_messages=16,
    )
    cache = SessionCache(settings)
    llm = FakeLLM()
    db = AsyncMock()
    workflow = AdvisorWorkflow(settings, db, cache, llm, object())
    conversations = FakeConversations()
    workflow.conversations = conversations

    for turn in range(16):
        recent = await cache.get_recent("user-1", "session-1", 16)
        summary = await cache.get_summary("user-1", "session-1")
        profile = await cache.get_profile("user-1", "session-1") or {}
        if turn == 0:
            slots = {"budget": 4000}
        elif turn == 1:
            slots = {"scenarios": ["冷链"]}
        elif turn == 8:
            slots = {"products": ["A100"]}
        else:
            slots = {}
        await workflow._persist(
            {
                "user_id": "user-1",
                "session_id": "session-1",
                "trace_id": f"trace-{turn}",
                "original_query": f"question-{turn}",
                "answer": f"answer-{turn}",
                "intent": IntentResult(
                    intent="recommendation",
                    slots=slots,
                    confidence=0.9,
                ),
                "recent_messages": recent,
                "summary": summary,
                "memory_profile": profile,
                "citations": [],
            }
        )

        if turn == 7:
            assert await cache.get_recent("user-1", "session-1", 16) == []

    assert len(llm.summary_calls) == 2
    assert llm.summary_calls[0][0] == ""
    assert len(llm.summary_calls[0][1]) == 16
    assert llm.summary_calls[1][0] == "summary-1"
    assert len(llm.summary_calls[1][1]) == 16
    assert await cache.get_recent("user-1", "session-1", 16) == []
    assert await cache.get_summary("user-1", "session-1") == "summary-2"
    assert await cache.get_profile("user-1", "session-1") == {
        "budget": 4000,
        "scenarios": ["冷链"],
        "products": ["A100"],
    }
    assert conversations.memories[-1][1]["budget"] == 4000


@pytest.mark.asyncio
async def test_rewrite_query_uses_structured_product_memory() -> None:
    llm = LLMService(Settings(llm_provider="local"))

    rewritten = await llm.rewrite_query(
        "它适合冷链吗？",
        recent_messages=[],
        summary="",
        profile={"products": ["A100"]},
    )

    assert "A100" in rewritten
