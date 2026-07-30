from langchain_core.documents import Document

from app.core.config import Settings
from app.rag.vector_store import MilvusVectorStore


class FakeMilvusClient:
    def __init__(self) -> None:
        self.created: dict | None = None
        self.upserted_collection: str | None = None

    def has_collection(self, collection: str) -> bool:
        return False

    def create_collection(self, **kwargs) -> None:
        self.created = kwargs

    def upsert(self, *, collection_name: str, data: list[dict]) -> None:
        self.upserted_collection = collection_name


def test_milvus_collection_isolated_by_embedding_dimension() -> None:
    store = MilvusVectorStore(Settings(milvus_collection="product_knowledge"))
    client = FakeMilvusClient()
    store.client = client
    document = Document(
        page_content="测试内容", metadata={"chunk_id": "chunk-1", "source": "test.md"}
    )

    store._add([document], [[0.0] * 1024])

    assert store.collection_name == "product_knowledge_1024"
    assert client.created is not None
    assert client.created["dimension"] == 1024
    assert client.created["max_length"] == 64
    assert client.upserted_collection == "product_knowledge_1024"
