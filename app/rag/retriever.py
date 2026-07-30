import asyncio
import logging
import re
from collections import defaultdict

import jieba
from langchain_core.documents import Document
from rank_bm25 import BM25Okapi

from app.core.config import Settings
from app.rag.embeddings import EmbeddingService
from app.rag.vector_store import VectorStore

logger = logging.getLogger(__name__)


def adaptive_top_k(query: str, minimum: int = 3, maximum: int = 12) -> int:
    score = minimum
    score += min(3, len(query) // 30)
    score += 2 * len(re.findall(r"对比|比较|分别|以及|和|、|方案", query))
    score += min(
        2,
        len(re.findall(r"[A-Za-z]{1,8}(?:[-_][A-Za-z]{1,8})?[-_]?\d{2,8}", query)),
    )
    return max(minimum, min(maximum, score))


def tokenize(text: str) -> list[str]:
    return [token.strip().lower() for token in jieba.lcut(text) if token.strip()]


class HybridRetriever:
    def __init__(self, settings: Settings, embeddings: EmbeddingService, vector_store: VectorStore):
        self.settings = settings
        self.embeddings = embeddings
        self.vector_store = vector_store
        self.documents: list[Document] = []
        self._bm25: BM25Okapi | None = None
    # 索引构建阶段
    async def index(self, documents: list[Document]) -> int:
        if not documents:
            return 0
        vectors = await self.embeddings.embed_documents([doc.page_content for doc in documents])
        await self.vector_store.add(documents, vectors)
        by_id = {doc.metadata.get("chunk_id"): doc for doc in self.documents}
        by_id.update({doc.metadata.get("chunk_id"): doc for doc in documents})
        self.documents = list(by_id.values())
        self._bm25 = BM25Okapi([tokenize(doc.page_content) for doc in self.documents])
        return len(documents)
    # 检索生成阶段
    async def retrieve(self, query: str) -> list[Document]:
        k = adaptive_top_k(query, self.settings.top_k_min, self.settings.top_k_max)
        query_vector = await self.embeddings.embed_query(query)
        dense_task = self.vector_store.search(query_vector, k * 2)
        sparse_task = asyncio.to_thread(self._sparse_search, query, k * 2)
        dense, sparse = await asyncio.gather(dense_task, sparse_task)
        fused = self._reciprocal_rank_fusion(dense, sparse)
        return await self._rerank(query, fused[: k * 2], self.settings.rerank_top_n)

    def _sparse_search(self, query: str, limit: int) -> list[tuple[Document, float]]:
        if not self._bm25 or not self.documents:
            return []
        scores = self._bm25.get_scores(tokenize(query))
        ranked = sorted(enumerate(scores), key=lambda item: item[1], reverse=True)[:limit]
        return [(self.documents[index], float(score)) for index, score in ranked if score > 0]

    @staticmethod
    def _reciprocal_rank_fusion(
        dense: list[tuple[Document, float]], sparse: list[tuple[Document, float]], constant: int = 60
    ) -> list[tuple[Document, float]]:
        scores: dict[str, float] = defaultdict(float)
        documents: dict[str, Document] = {}
        for results, weight in ((dense, 1.0), (sparse, 0.85)):
            for rank, (document, _) in enumerate(results, 1):
                key = document.metadata.get("chunk_id") or document.page_content
                documents[key] = document
                scores[key] += weight / (constant + rank)
        return [(documents[key], score) for key, score in sorted(scores.items(), key=lambda item: item[1], reverse=True)]

    async def _rerank(
        self, query: str, candidates: list[tuple[Document, float]], top_n: int
    ) -> list[Document]:
        if not candidates:
            return []
        if self.settings.llm_provider == "dashscope" and self.settings.dashscope_api_key:
            try:
                ranked = await asyncio.to_thread(
                    self._dashscope_rerank,
                    query,
                    [document.page_content for document, _ in candidates],
                    min(top_n, len(candidates)),
                )
                result = []
                for index, score in ranked:
                    if index < 0 or index >= len(candidates):
                        raise ValueError(f"DashScope reranker returned invalid index: {index}")
                    document = candidates[index][0]
                    document.metadata["score"] = score
                    result.append(document)
                return result
            except Exception as exc:
                logger.warning("DashScope reranker unavailable, using fused ranking: %s", exc)
        result = []
        for document, score in candidates[:top_n]:
            document.metadata["score"] = float(score)
            result.append(document)
        return result

    def _dashscope_rerank(
        self, query: str, documents: list[str], top_n: int
    ) -> list[tuple[int, float]]:
        import dashscope

        response = dashscope.TextReRank.call(
            api_key=self.settings.dashscope_api_key,
            model=self.settings.rerank_model,
            query=query,
            documents=documents,
            top_n=top_n,
            return_documents=False,
        )
        if response.status_code != 200:
            raise RuntimeError(f"DashScope rerank error: {response.code} {response.message}")
        results = response.output.get("results", [])
        if not results:
            raise RuntimeError("DashScope reranker returned no results")
        return [
            (int(item["index"]), float(item["relevance_score"]))
            for item in results
        ]
