import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import admin, chat, health, products
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.mysql import close_mysql, create_tables
from app.rag.embeddings import EmbeddingService
from app.rag.loaders import load_directory
from app.rag.retriever import HybridRetriever
from app.rag.vector_store import create_vector_store
from app.services.cache import SessionCache
from app.services.llm import LLMService

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

settings = get_settings()
configure_logging(settings.debug)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    cache = SessionCache(settings)
    await cache.connect()
    vector_store = await create_vector_store(settings)
    embeddings = EmbeddingService(settings)
    retriever = HybridRetriever(settings, embeddings, vector_store)
    llm = LLMService(settings)
    app.state.vector_ready = True

    try:
        await create_tables()
    except Exception as exc:
        logger.warning("MySQL schema initialization skipped: %s", exc)

    knowledge_dir = Path("data/knowledge")
    try:
        documents = load_directory(knowledge_dir) if knowledge_dir.exists() else []
        if documents:
            await retriever.index(documents)
            logger.info("Indexed %s knowledge chunks", len(documents))
    except Exception as exc:
        app.state.vector_ready = False
        logger.exception("Initial knowledge indexing failed: %s", exc)

    app.state.cache = cache
    app.state.retriever = retriever
    app.state.llm = llm
    yield
    await cache.close()
    await close_mysql()


app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="基于 LangGraph、RAG 与 Agent 工具调用的企业产品咨询推荐系统",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if settings.app_env == "development" else [],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_json_charset(request, call_next):
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if content_type == "application/json":
        response.headers["content-type"] = "application/json; charset=utf-8"
    return response


app.include_router(health.router)
app.include_router(chat.router, prefix=settings.api_prefix)
app.include_router(products.router, prefix=settings.api_prefix)
app.include_router(admin.router, prefix=settings.api_prefix)

if FRONTEND_DIR.is_dir():
    app.mount("/ui/static", StaticFiles(directory=FRONTEND_DIR), name="ui-static")


@app.get("/")
async def root() -> dict:
    return {
        "name": settings.app_name,
        "docs": "/docs",
        "health": "/health",
        "ui": "/ui",
    }


@app.get("/ui")
@app.get("/ui/")
async def ui() -> FileResponse:
    index = FRONTEND_DIR / "index.html"
    if not index.is_file():
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="前端页面未部署")
    return FileResponse(index)
