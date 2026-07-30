import hashlib
from pathlib import Path

from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_core.documents import Document

from app.rag.splitter import build_knowledge_splitter


SUPPORTED_SUFFIXES = {".pdf", ".txt", ".md"}


def load_file(path: Path) -> list[Document]:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        documents = PyPDFLoader(str(path)).load()
    elif suffix in {".txt", ".md"}:
        documents = TextLoader(str(path), encoding="utf-8", autodetect_encoding=True).load()
    else:
        raise ValueError(f"Unsupported document type: {suffix}")
    for document in documents:
        document.metadata["source"] = path.name
        document.metadata["title"] = path.stem
        if "page" in document.metadata:
            document.metadata["page"] = int(document.metadata["page"]) + 1
    return documents


def load_and_split(path: Path, chunk_size: int = 500, chunk_overlap: int = 80) -> list[Document]:
    splitter = build_knowledge_splitter(chunk_size, chunk_overlap)
    chunks = splitter.split_documents(load_file(path))
    for index, chunk in enumerate(chunks):
        raw = f"{path.resolve()}:{chunk.metadata.get('page')}:{index}:{chunk.page_content}"
        chunk.metadata["chunk_id"] = hashlib.sha1(raw.encode("utf-8")).hexdigest()
        chunk.metadata["chunk_index"] = index
    return chunks


def load_directory(directory: Path) -> list[Document]:
    documents: list[Document] = []
    for path in sorted(directory.rglob("*")):
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES:
            documents.extend(load_and_split(path))
    return documents

