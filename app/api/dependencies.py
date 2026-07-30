from fastapi import Request

from app.rag.retriever import HybridRetriever
from app.services.cache import SessionCache
from app.services.llm import LLMService


def get_cache(request: Request) -> SessionCache:
    return request.app.state.cache


def get_llm(request: Request) -> LLMService:
    return request.app.state.llm


def get_retriever(request: Request) -> HybridRetriever:
    return request.app.state.retriever

