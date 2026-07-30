import logging
import re
from typing import Any, Literal

from langgraph.graph import END, START, StateGraph
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.graph.state import AdvisorState
from app.repositories.conversation import ConversationRepository
from app.repositories.product import ProductRepository
from app.schemas.chat import IntentResult
from app.services.cache import SessionCache
from app.services.llm import LLMService
from app.rag.retriever import HybridRetriever
from app.tools.product_tools import ProductTools

logger = logging.getLogger(__name__)


class AdvisorWorkflow:
    def __init__(
        self,
        settings: Settings,
        db: AsyncSession,
        cache: SessionCache,
        llm: LLMService,
        retriever: HybridRetriever,
    ):
        self.settings = settings
        self.db = db
        self.cache = cache
        self.llm = llm
        self.retriever = retriever
        self.conversations = ConversationRepository(db)
        self.products = ProductTools(ProductRepository(db))
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(AdvisorState)
        graph.add_node("load_memory", self._load_memory)
        graph.add_node("rewrite_query", self._rewrite_query)
        graph.add_node("identify_intent", self._identify_intent)
        graph.add_node("validate", self._validate)
        graph.add_node("smalltalk", self._smalltalk)
        graph.add_node("compare", self._compare)
        graph.add_node("recommend", self._recommend)
        graph.add_node("retrieve", self._retrieve)
        graph.add_node("generate", self._generate)
        graph.add_node("persist", self._persist)

        graph.add_edge(START, "load_memory")
        graph.add_edge("load_memory", "rewrite_query")
        graph.add_edge("rewrite_query", "identify_intent")
        graph.add_edge("identify_intent", "validate")
        graph.add_conditional_edges(
            "validate",
            self._route,
            {
                "smalltalk": "smalltalk",
                "compare": "compare",
                "recommend": "recommend",
                "rag": "retrieve",
            },
        )
        graph.add_edge("smalltalk", "persist")
        graph.add_edge("compare", "retrieve")
        graph.add_edge("recommend", "retrieve")
        graph.add_edge("retrieve", "generate")
        graph.add_edge("generate", "persist")
        graph.add_edge("persist", END)
        return graph.compile()

    async def run(self, initial_state: AdvisorState) -> AdvisorState:
        return await self.graph.ainvoke(initial_state)

    async def _load_memory(self, state: AdvisorState) -> dict:
        recent = await self.cache.get_recent(
            state["user_id"], state["session_id"], self.settings.memory_window_size * 2
        )
        summary = await self.cache.get_summary(state["user_id"], state["session_id"])
        profile = await self.cache.get_profile(state["user_id"], state["session_id"])
        if profile is None:
            try:
                persisted = await self.conversations.get_memory(
                    state["session_id"], state["user_id"]
                )
                if persisted:
                    persisted_summary, persisted_profile = persisted
                    if not summary and persisted_summary:
                        summary = persisted_summary
                        await self.cache.set_summary(
                            state["user_id"], state["session_id"], summary
                        )
                    profile = persisted_profile
            except Exception as exc:
                logger.warning("Persistent memory read failed: %s", exc)
            profile = profile or {}
            await self.cache.set_profile(
                state["user_id"], state["session_id"], profile
            )
        return {
            "recent_messages": recent,
            "summary": summary,
            "memory_profile": profile or {},
        }

    async def _rewrite_query(self, state: AdvisorState) -> dict:
        rewritten = await self.llm.rewrite_query(
            state["original_query"],
            state.get("recent_messages", []),
            state.get("summary", ""),
            state.get("memory_profile", {}),
        )
        return {"rewritten_query": rewritten}

    async def _identify_intent(self, state: AdvisorState) -> dict:
        intent = await self.llm.classify_intent(state["rewritten_query"])
        merged_slots = self._merge_profile(
            state.get("memory_profile", {}), intent.slots
        )
        return {"intent": intent.model_copy(update={"slots": merged_slots})}

    @staticmethod
    def _route(state: AdvisorState) -> Literal["smalltalk", "compare", "recommend", "rag"]:
        mapping = {
            "smalltalk": "smalltalk",
            "product_compare": "compare",
            "recommendation": "recommend",
        }
        return mapping.get(state["intent"].intent, "rag")

    @staticmethod
    def _merge_profile(
        existing: dict[str, Any], current: dict[str, Any]
    ) -> dict[str, Any]:
        merged = dict(existing)
        for key, value in current.items():
            if value in (None, "", [], {}):
                continue
            if isinstance(value, list):
                previous = merged.get(key, [])
                previous = previous if isinstance(previous, list) else []
                merged[key] = [
                    *previous,
                    *[item for item in value if item not in previous],
                ]
            elif isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            else:
                merged[key] = value
        return merged

    async def _validate(self, state: AdvisorState) -> dict:
        intent = state["intent"]
        errors = list(state.get("errors", []))
        if intent.intent == "product_compare" and len(intent.slots.get("products", [])) < 2:
            errors.append("产品对比缺少两个明确型号")
        if intent.confidence < 0.6:
            intent = IntentResult(intent="unknown", slots=intent.slots, confidence=intent.confidence)
        return {"intent": intent, "errors": errors}



    async def _smalltalk(self, state: AdvisorState) -> dict:
        query = state["original_query"]
        if "谢谢" in query:
            answer = "不客气。如果你提供使用场景、预算和关键参数，我还能继续帮你做产品选型。"
        else:
            answer = "你好，我是智能产品咨询推荐系统，我可以查询产品参数、比较型号、分析适用场景，并按预算和需求推荐产品，如果有产品问题，请随时告诉我。目前不支持回答其他问题。"
        return {"answer": answer, "citations": [], "recommended_products": []}

    async def _compare(self, state: AdvisorState) -> dict:
        try:
            context, products = await self.products.compare(state["intent"].slots)
            return {"tool_context": context, "recommended_products": products}
        except Exception as exc:
            logger.warning("Product compare tool failed: %s", exc)
            return {"tool_context": "产品数据库暂时不可用，将仅依据知识库资料回答。"}

    async def _recommend(self, state: AdvisorState) -> dict:
        try:
            context, products = await self.products.recommend(state["intent"].slots)
            return {"tool_context": context, "recommended_products": products}
        except Exception as exc:
            logger.warning("Product recommendation tool failed: %s", exc)
            return {"tool_context": "产品数据库暂时不可用，将仅依据知识库资料给出建议。"}

    async def _retrieve(self, state: AdvisorState) -> dict:
        documents = await self.retriever.retrieve(state["rewritten_query"])
        return {"documents": documents}

    async def _generate(self, state: AdvisorState) -> dict:
        documents = state.get("documents", [])
        answer = await self.llm.answer(
            state["rewritten_query"],
            documents,
            tool_context=state.get("tool_context", ""),
            intent=state["intent"].intent,
        )
        citations = []
        for document in documents:
            metadata = document.metadata
            citations.append(
                {
                    "source": metadata.get("source", "未知来源"),
                    "page": metadata.get("page"),
                    "title": metadata.get("title"),
                    "score": metadata.get("score"),
                    "chunk_id": metadata.get("chunk_id"),
                }
            )
        return {"answer": answer, "citations": citations}

    async def _persist(self, state: AdvisorState) -> dict:
        user_message = {"role": "user", "content": state["original_query"]}
        assistant_message = {"role": "assistant", "content": state["answer"]}
        await self.cache.append_message(
            state["user_id"], state["session_id"], user_message,
            max_messages=self.settings.summary_trigger_messages,
        )
        await self.cache.append_message(
            state["user_id"], state["session_id"], assistant_message,
            max_messages=self.settings.summary_trigger_messages,
        )

        recent = [*state.get("recent_messages", []), user_message, assistant_message]
        summary = state.get("summary", "")
        memory_profile = self._merge_profile(
            state.get("memory_profile", {}), state["intent"].slots
        )
        await self.cache.set_profile(
            state["user_id"], state["session_id"], memory_profile
        )
        if len(recent) >= self.settings.summary_trigger_messages:
            summary = await self.llm.summarize(summary, recent)
            await self.cache.set_summary(state["user_id"], state["session_id"], summary)
            await self.cache.clear_recent(state["user_id"], state["session_id"])
            recent = []

        try:
            title = re.sub(r"\s+", " ", state["original_query"]).strip()[:40]
            conversation = await self.conversations.get_or_create(
                state["session_id"], state["user_id"], title
            )
            await self.conversations.add_message(
                conversation,
                "user",
                state["original_query"],
                intent=state["intent"].intent,
                trace_id=state["trace_id"],
            )
            await self.conversations.add_message(
                conversation,
                "assistant",
                state["answer"],
                intent=state["intent"].intent,
                trace_id=state["trace_id"],
                citations=state.get("citations", []),
            )
            await self.conversations.update_memory(
                conversation.id, summary, memory_profile
            )
            await self.db.commit()
        except Exception as exc:
            await self.db.rollback()
            logger.warning("MySQL persistence failed; response remains available in cache: %s", exc)
        return {
            "summary": summary,
            "memory_profile": memory_profile,
            "recent_messages": recent,
        }
