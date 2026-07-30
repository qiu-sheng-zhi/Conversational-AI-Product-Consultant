import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_cache, get_llm, get_retriever
from app.core.config import Settings, get_settings
from app.db.mysql import get_db
from app.graph.workflow import AdvisorWorkflow
from app.repositories.conversation import ConversationRepository
from app.schemas.chat import ChatRequest, ChatResponse, HistoryMessage, HistoryResponse
from app.services.cache import SessionCache
from app.services.llm import LLMService
from app.rag.retriever import HybridRetriever

router = APIRouter(prefix="/chat", tags=["智能咨询"])


@router.post("", response_model=ChatResponse)
async def chat(
        payload: ChatRequest,
        db: AsyncSession = Depends(get_db),
        cache: SessionCache = Depends(get_cache),
        llm: LLMService = Depends(get_llm),
        retriever: HybridRetriever = Depends(get_retriever),
        settings: Settings = Depends(get_settings),
) -> ChatResponse:
    started = time.perf_counter()
    session_id = payload.session_id or uuid.uuid4().hex
    trace_id = uuid.uuid4().hex
    request_id = payload.request_id or trace_id

    cached = await cache.get_request_result(payload.user_id, request_id)
    if cached:
        return ChatResponse.model_validate(cached)
    if not await cache.acquire_request(payload.user_id, request_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="相同 request_id 的任务正在处理，请稍后查询或重试。",
        )

    workflow = AdvisorWorkflow(settings, db, cache, llm, retriever)
    result = await workflow.run(
        {
            "user_id": payload.user_id,
            "session_id": session_id,
            "trace_id": trace_id,
            "original_query": payload.message,
            "tool_context": "",
            "documents": [],
            "recommended_products": [],
            "citations": [],
            "errors": [],
        }
    )
    response = ChatResponse(
        session_id=session_id,
        trace_id=trace_id,
        answer=result["answer"],
        intent=result["intent"],
        citations=result.get("citations", []),
        recommended_products=result.get("recommended_products", []),
        latency_ms=int((time.perf_counter() - started) * 1000),
    )
    await cache.complete_request(payload.user_id, request_id, response.model_dump(mode="json"))
    return response


@router.get("/{session_id}/history", response_model=HistoryResponse)
async def history(
        session_id: str,
        user_id: str = Query(min_length=1, max_length=64),
        limit: int = Query(default=20, ge=1, le=100),
        before_id: int | None = Query(default=None, ge=1),
        db: AsyncSession = Depends(get_db),
) -> HistoryResponse:
    rows, next_cursor = await ConversationRepository(db).history(
        session_id, user_id, limit, before_id
    )
    return HistoryResponse(
        session_id=session_id,
        messages=[
            HistoryMessage(
                id=row.id,
                role=row.role,
                content=row.content,
                created_at=row.created_at.isoformat(),
                citations=row.citations,
            )
            for row in rows
        ],
        next_cursor=next_cursor,
    )
