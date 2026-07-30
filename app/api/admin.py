import hashlib
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.api.dependencies import get_retriever
from app.rag.loaders import SUPPORTED_SUFFIXES, load_and_split
from app.rag.retriever import HybridRetriever

router = APIRouter(prefix="/admin", tags=["知识库管理"])
KNOWLEDGE_DIR = Path("data/knowledge")


@router.post("/knowledge/ingest")
async def ingest_document(
    file: UploadFile = File(...), retriever: HybridRetriever = Depends(get_retriever)
) -> dict:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=400, detail=f"仅支持：{sorted(SUPPORTED_SUFFIXES)}")
    content = await file.read()
    if len(content) > 30 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="单个文件不能超过 30MB")
    digest = hashlib.sha256(content).hexdigest()[:12]
    safe_name = f"{digest}_{Path(file.filename or 'document').name}"
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    destination = KNOWLEDGE_DIR / safe_name
    destination.write_bytes(content)
    chunks = load_and_split(destination)
    indexed = await retriever.index(chunks)
    return {"filename": safe_name, "chunks": indexed, "sha256": digest}

