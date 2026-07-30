import pytest
from langchain_core.documents import Document

from app.core.config import Settings
from app.rag.embeddings import EmbeddingService
from app.rag.retriever import HybridRetriever, adaptive_top_k
from app.rag.vector_store import MemoryVectorStore


def test_adaptive_top_k_increases_for_complex_query() -> None:
    simple = adaptive_top_k("A100 价格", 3, 12)
    complex_value = adaptive_top_k("请分别比较 A100、A200 以及 G300 的价格、功耗和适用方案", 3, 12)
    assert complex_value > simple
    assert 3 <= complex_value <= 12


@pytest.mark.asyncio
async def test_hybrid_retriever_returns_expected_document() -> None:
    settings = Settings(llm_provider="local", vector_backend="memory", rerank_top_n=2)
    retriever = HybridRetriever(settings, EmbeddingService(settings), MemoryVectorStore())
    documents = [
        Document(page_content="HT-A200 防护等级 IP67，续航 16 小时。", metadata={"chunk_id": "1", "source": "handheld.md"}),
        Document(page_content="G500 支持 Docker 容器和 OPC UA。", metadata={"chunk_id": "2", "source": "gateway.md"}),
    ]
    await retriever.index(documents)
    results = await retriever.retrieve("哪款设备支持 Docker 容器？")
    assert results[0].metadata["source"] == "gateway.md"


@pytest.mark.asyncio
async def test_dashscope_reranker_uses_returned_indexes(monkeypatch) -> None:
    settings = Settings(
        llm_provider="dashscope",
        dashscope_api_key="test-key",
        rerank_model="qwen3-rerank",
        vector_backend="memory",
        rerank_top_n=2,
    )
    retriever = HybridRetriever(settings, EmbeddingService(settings), MemoryVectorStore())
    candidates = [
        (Document(page_content="A200 防护等级 IP67。", metadata={"chunk_id": "1"}), 0.8),
        (Document(page_content="G500 支持 Docker。", metadata={"chunk_id": "2"}), 0.7),
    ]

    monkeypatch.setattr(
        retriever,
        "_dashscope_rerank",
        lambda query, documents, top_n: [(1, 0.95), (0, 0.25)],
    )

    results = await retriever._rerank("哪款设备支持 Docker？", candidates, top_n=2)

    assert [document.metadata["chunk_id"] for document in results] == ["2", "1"]
    assert results[0].metadata["score"] == 0.95
