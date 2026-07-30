from typing import Any, TypedDict

from langchain_core.documents import Document

from app.schemas.chat import IntentResult


class AdvisorState(TypedDict, total=False):
    user_id: str
    session_id: str
    trace_id: str
    original_query: str
    rewritten_query: str
    recent_messages: list[dict[str, Any]]
    summary: str
    memory_profile: dict[str, Any]
    intent: IntentResult
    documents: list[Document]
    tool_context: str
    recommended_products: list[dict[str, Any]]
    answer: str
    citations: list[dict[str, Any]]
    errors: list[str]
