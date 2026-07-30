import argparse
import asyncio
from pathlib import Path

from app.core.config import get_settings
from app.rag.embeddings import EmbeddingService
from app.rag.loaders import load_and_split, load_directory
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import MilvusVectorStore, create_vector_store


async def main(path: Path) -> None:
    settings = get_settings()
    store = await create_vector_store(settings)
    if settings.vector_backend == "milvus" and not isinstance(store, MilvusVectorStore):
        raise RuntimeError(
            f"Milvus is configured but unavailable at {settings.milvus_uri}. "
            "No vectors were persisted. Start Milvus and retry."
        )

    retriever = HybridRetriever(settings, EmbeddingService(settings), store)
    documents = load_directory(path) if path.is_dir() else load_and_split(path)
    indexed = await retriever.index(documents)
    print(f"Indexed {indexed} chunks from {path}")
    print(f"Embedding model: {settings.embedding_model}")
    if isinstance(store, MilvusVectorStore):
        print(f"Vector dimension: {store.dimension}")
        print(f"Milvus URI: {settings.milvus_uri}")
        print(f"Milvus collection: {store.collection_name}")
    else:
        print("Vector backend: memory (data will be lost when this process exits)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest product documents into the vector index")
    parser.add_argument("path", nargs="?", default="data/knowledge")
    asyncio.run(main(Path(parser.parse_args().path)))
