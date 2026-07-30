from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    user_id: str = Field(min_length=1, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)
    message: str = Field(min_length=1, max_length=8000)
    request_id: str | None = Field(default=None, max_length=64)


class IntentResult(BaseModel):
    intent: Literal[
        "product_query", "product_compare", "recommendation", "solution", "smalltalk", "unknown"
    ] = "unknown"
    slots: dict[str, Any] = Field(default_factory=dict)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)


class Citation(BaseModel):
    source: str
    page: int | None = None
    title: str | None = None
    score: float | None = None
    chunk_id: str | None = None


class ChatResponse(BaseModel):
    session_id: str
    trace_id: str
    answer: str
    intent: IntentResult
    citations: list[Citation] = Field(default_factory=list)
    recommended_products: list[dict[str, Any]] = Field(default_factory=list)
    latency_ms: int


class HistoryMessage(BaseModel):
    id: int
    role: str
    content: str
    created_at: str
    citations: list[dict[str, Any]] = Field(default_factory=list)


class HistoryResponse(BaseModel):
    session_id: str
    messages: list[HistoryMessage]
    next_cursor: int | None = None

