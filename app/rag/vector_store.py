import asyncio
import json
import logging
import math
from typing import Protocol

from langchain_core.documents import Document

from app.core.config import Settings

logger = logging.getLogger(__name__)


class VectorStore(Protocol):
    async def add(self, documents: list[Document], vectors: list[list[float]]) -> None: ...
    async def search(self, vector: list[float], limit: int) -> list[tuple[Document, float]]: ...


class MemoryVectorStore:
    def __init__(self):
        self.documents: list[Document] = []
        self.vectors: list[list[float]] = []

    async def add(self, documents: list[Document], vectors: list[list[float]]) -> None:
        existing = {doc.metadata.get("chunk_id"): index for index, doc in enumerate(self.documents)}
        for document, vector in zip(documents, vectors, strict=True):
            chunk_id = document.metadata.get("chunk_id")
            if chunk_id in existing:
                index = existing[chunk_id]
                self.documents[index] = document
                self.vectors[index] = vector
            else:
                self.documents.append(document)
                self.vectors.append(vector)

    async def search(self, vector: list[float], limit: int) -> list[tuple[Document, float]]:
        scored = [(document, self._cosine(vector, stored)) for document, stored in zip(self.documents, self.vectors)]
        return sorted(scored, key=lambda item: item[1], reverse=True)[:limit]

    @staticmethod
    def _cosine(left: list[float], right: list[float]) -> float:
        denominator = math.sqrt(sum(x * x for x in left)) * math.sqrt(sum(x * x for x in right))
        return sum(x * y for x, y in zip(left, right)) / denominator if denominator else 0.0


class MilvusVectorStore:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.client = None
        self.collection_name: str | None = None
        self.dimension: int | None = None

    async def connect(self) -> None:
        await asyncio.to_thread(self._connect)

    def _connect(self) -> None:
        from pymilvus import MilvusClient

        kwargs = {"uri": self.settings.milvus_uri}
        if self.settings.milvus_token:
            kwargs["token"] = self.settings.milvus_token
        self.client = MilvusClient(**kwargs)

    async def add(self, documents: list[Document], vectors: list[list[float]]) -> None:
        if not documents:
            return
        if self.client is None:
            await self.connect()
        await asyncio.to_thread(self._add, documents, vectors)

    def _add(self, documents: list[Document], vectors: list[list[float]]) -> None:
        dimension = len(vectors[0])
        self.dimension = dimension
        collection = f"{self.settings.milvus_collection}_{dimension}"
        self.collection_name = collection
        if not self.client.has_collection(collection):
            self.client.create_collection(
                collection_name=collection,
                dimension=dimension,
                primary_field_name="id",
                id_type="string",
                max_length=64,
                vector_field_name="vector",
                metric_type="COSINE",
                auto_id=False,
                enable_dynamic_field=True,
            )
        rows = [
            {
                "id": doc.metadata["chunk_id"],
                "vector": vector,
                "text": doc.page_content,
                "metadata_json": json.dumps(doc.metadata, ensure_ascii=False),
            }
            for doc, vector in zip(documents, vectors, strict=True)
        ]
        self.client.upsert(collection_name=collection, data=rows)

    async def search(self, vector: list[float], limit: int) -> list[tuple[Document, float]]:
        if self.client is None:
            await self.connect()
        return await asyncio.to_thread(self._search, vector, limit)

    def _search(self, vector: list[float], limit: int) -> list[tuple[Document, float]]:
        collection = self.collection_name or f"{self.settings.milvus_collection}_{len(vector)}"
        results = self.client.search(
            collection_name=collection,
            data=[vector],
            limit=limit,
            output_fields=["text", "metadata_json"],
            search_params={"metric_type": "COSINE", "params": {}},
        )
        output = []
        for hit in results[0]:
            entity = hit.get("entity", {})
            metadata = json.loads(entity.get("metadata_json", "{}"))
            output.append((Document(page_content=entity.get("text", ""), metadata=metadata), float(hit["distance"])))
        return output


async def create_vector_store(settings: Settings) -> VectorStore:
    if settings.vector_backend == "milvus":
        store = MilvusVectorStore(settings)
        try:
            await store.connect()
            return store
        except Exception as exc:
            logger.warning("Milvus unavailable; using memory vector store: %s", exc)
    return MemoryVectorStore()
