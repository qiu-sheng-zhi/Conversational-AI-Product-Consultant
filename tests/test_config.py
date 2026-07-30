from app.core.config import Settings


def test_redis_cluster_nodes_accept_comma_separated_env(monkeypatch) -> None:
    monkeypatch.setenv("REDIS_CLUSTER_NODES", "redis-1:6379,redis-2:6379,redis-3:6379")
    settings = Settings()
    assert settings.redis_cluster_nodes == [
        "redis-1:6379",
        "redis-2:6379",
        "redis-3:6379",
    ]


def test_redis_cluster_nodes_accept_json_env(monkeypatch) -> None:
    monkeypatch.setenv(
        "REDIS_CLUSTER_NODES", '["redis-1:6379","redis-2:6379","redis-3:6379"]'
    )
    settings = Settings()
    assert settings.redis_cluster_nodes == [
        "redis-1:6379",
        "redis-2:6379",
        "redis-3:6379",
    ]
