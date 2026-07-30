from fastapi import APIRouter, Request
from sqlalchemy import text

from app.db.mysql import SessionFactory

router = APIRouter(tags=["系统状态"])


@router.get("/health")
async def health(request: Request) -> dict:
    components = {
        "api": "up",
        "mysql": "down",
        "redis": "memory-fallback",
        "vector": "up" if getattr(request.app.state, "vector_ready", False) else "down",
    }
    try:
        async with SessionFactory() as session:
            await session.execute(text("SELECT 1"))
        components["mysql"] = "up"
    except Exception:
        pass
    cache = request.app.state.cache
    if cache.client:
        try:
            await cache.client.ping()
            components["redis"] = "up"
        except Exception:
            components["redis"] = "down"
    degraded = any(value in {"down", "memory-fallback"} for value in components.values())
    return {"status": "degraded" if degraded else "ok", "components": components}
