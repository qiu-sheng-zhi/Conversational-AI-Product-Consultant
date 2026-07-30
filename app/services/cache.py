import json
import logging
import time
from collections import defaultdict
from typing import Any

from redis.asyncio import Redis, RedisCluster
from redis.asyncio.cluster import ClusterNode

from app.core.config import Settings

logger = logging.getLogger(__name__)

ACQUIRE_REQUEST_LUA = """
local key = KEYS[1]
local ttl = tonumber(ARGV[1])
if redis.call('EXISTS', key) == 1 then
  return 0
end
redis.call('SET', key, 'processing', 'EX', ttl)
return 1
"""

COMPLETE_REQUEST_LUA = """
local key = KEYS[1]
local payload = ARGV[1]
local ttl = tonumber(ARGV[2])
redis.call('SET', key, payload, 'EX', ttl)
return 1
"""


class SessionCache:
    """Redis-backed session isolation with an in-process development fallback."""

    def __init__(self, settings: Settings):
        self.settings = settings
        self.client: Redis | RedisCluster | None = None
        self.local_messages: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.local_requests: dict[str, tuple[float, str]] = {}

    async def connect(self) -> None:
        try:
            if self.settings.redis_cluster_nodes:
                nodes = []
                for node in self.settings.redis_cluster_nodes:
                    host, port = node.rsplit(":", 1)
                    nodes.append(ClusterNode(host, int(port)))
                self.client = RedisCluster(startup_nodes=nodes, decode_responses=True)
            else:
                self.client = Redis.from_url(self.settings.redis_url, decode_responses=True)
            await self.client.ping()
            logger.info("Redis session store connected")
        except Exception as exc:  # infrastructure fallback is intentional for local demos
            logger.warning("Redis unavailable; using in-memory session cache: %s", exc)
            if self.client:
                await self.client.aclose()
            self.client = None

    async def close(self) -> None:
        if self.client:
            await self.client.aclose()

    @staticmethod
    def _session_key(user_id: str, session_id: str) -> str:
        return f"session:{{{user_id}:{session_id}}}:messages"

    @staticmethod
    def _request_key(user_id: str, request_id: str) -> str:
        return f"request:{{{user_id}}}:{request_id}"

    @staticmethod
    def _profile_key(user_id: str, session_id: str) -> str:
        return f"session:{{{user_id}:{session_id}}}:profile"

    async def append_message(
        self, user_id: str, session_id: str, message: dict[str, Any], max_messages: int = 40
    ) -> None:
        key = self._session_key(user_id, session_id)
        payload = json.dumps(message, ensure_ascii=False)
        if self.client:
            pipe = self.client.pipeline()
            pipe.rpush(key, payload)
            pipe.ltrim(key, -max_messages, -1)
            pipe.expire(key, 86400 * 7)
            await pipe.execute()
            return
        self.local_messages[key].append(message)
        self.local_messages[key] = self.local_messages[key][-max_messages:]

    async def get_recent(self, user_id: str, session_id: str, limit: int) -> list[dict[str, Any]]:
        key = self._session_key(user_id, session_id)
        if self.client:
            rows = await self.client.lrange(key, -limit, -1)
            return [json.loads(row) for row in rows]
        return self.local_messages[key][-limit:]

    async def get_summary(self, user_id: str, session_id: str) -> str:
        key = f"session:{{{user_id}:{session_id}}}:summary"
        if self.client:
            return await self.client.get(key) or ""
        item = self.local_requests.get(key)
        return item[1] if item and item[0] > time.monotonic() else ""

    async def set_summary(self, user_id: str, session_id: str, summary: str) -> None:
        key = f"session:{{{user_id}:{session_id}}}:summary"
        if self.client:
            await self.client.set(key, summary, ex=86400 * 30)
            return
        self.local_requests[key] = (time.monotonic() + 86400 * 30, summary)

    async def get_profile(self, user_id: str, session_id: str) -> dict[str, Any] | None:
        key = self._profile_key(user_id, session_id)
        if self.client:
            value = await self.client.get(key)
        else:
            item = self.local_requests.get(key)
            value = item[1] if item and item[0] > time.monotonic() else None
        if not value:
            return None
        profile = json.loads(value)
        return profile if isinstance(profile, dict) else None

    async def set_profile(self, user_id: str, session_id: str, profile: dict[str, Any]) -> None:
        key = self._profile_key(user_id, session_id)
        payload = json.dumps(profile, ensure_ascii=False)
        if self.client:
            await self.client.set(key, payload, ex=86400 * 30)
            return
        self.local_requests[key] = (time.monotonic() + 86400 * 30, payload)

    async def clear_recent(self, user_id: str, session_id: str) -> None:
        key = self._session_key(user_id, session_id)
        if self.client:
            await self.client.delete(key)
            return
        self.local_messages.pop(key, None)

    async def acquire_request(self, user_id: str, request_id: str, ttl: int = 60) -> bool:
        key = self._request_key(user_id, request_id)
        if self.client:
            result = await self.client.eval(ACQUIRE_REQUEST_LUA, 1, key, ttl)
            return bool(result)
        now = time.monotonic()
        existing = self.local_requests.get(key)
        if existing and existing[0] > now:
            return False
        self.local_requests[key] = (now + ttl, "processing")
        return True

    async def complete_request(
        self, user_id: str, request_id: str, response: dict[str, Any], ttl: int = 3600
    ) -> None:
        key = self._request_key(user_id, request_id)
        payload = json.dumps(response, ensure_ascii=False)
        if self.client:
            await self.client.eval(COMPLETE_REQUEST_LUA, 1, key, payload, ttl)
            return
        self.local_requests[key] = (time.monotonic() + ttl, payload)

    async def get_request_result(self, user_id: str, request_id: str) -> dict[str, Any] | None:
        key = self._request_key(user_id, request_id)
        if self.client:
            value = await self.client.get(key)
        else:
            item = self.local_requests.get(key)
            value = item[1] if item and item[0] > time.monotonic() else None
        if not value or value == "processing":
            return None
        return json.loads(value)
