import json
from functools import lru_cache
from typing import Annotated

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "智能产品咨询推荐系统"
    app_env: str = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"
    secret_key: str = "change-me-in-production"

    llm_provider: str = "local"
    dashscope_api_key: str = ""
    chat_model: str = "qwen-plus"
    embedding_model: str = "text-embedding-v3"
    rerank_model: str = "qwen3-rerank"

    vector_backend: str = "memory"
    milvus_uri: str = "http://localhost:19530"
    milvus_token: str = ""
    milvus_collection: str = "product_knowledge"

    mysql_dsn: str = "mysql+aiomysql://product_ai:product_ai@localhost:3306/product_ai?charset=utf8mb4"
    redis_url: str = "redis://localhost:6379/0"
    redis_cluster_nodes: Annotated[list[str], NoDecode] = Field(default_factory=list)

    top_k_min: int = 3
    top_k_max: int = 12
    rerank_top_n: int = 5
    memory_window_size: int = 8
    summary_trigger_messages: int = 16
    request_timeout_seconds: int = 30

    @field_validator("redis_cluster_nodes", mode="before")
    @classmethod
    def parse_cluster_nodes(cls, value: object) -> list[str]:
        if value in (None, ""):
            return []
        if isinstance(value, str):
            stripped = value.strip()
            if stripped.startswith("["):
                parsed = json.loads(stripped)
                if not isinstance(parsed, list):
                    raise ValueError("REDIS_CLUSTER_NODES JSON value must be a list")
                return [str(item).strip() for item in parsed if str(item).strip()]
            return [item.strip() for item in value.split(",") if item.strip()]
        return list(value)  # type: ignore[arg-type]

    @field_validator("top_k_max")
    @classmethod
    def validate_top_k(cls, value: int, info) -> int:
        minimum = info.data.get("top_k_min", 1)
        if value < minimum:
            raise ValueError("top_k_max must be >= top_k_min")
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
