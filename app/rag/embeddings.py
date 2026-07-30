import asyncio
import hashlib
import math
import re

from app.core.config import Settings


class EmbeddingService:
    def __init__(self, settings: Settings, local_dimension: int = 384):
        self.settings = settings
        self.local_dimension = local_dimension

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if self.settings.llm_provider == "dashscope" and self.settings.dashscope_api_key:
            return await asyncio.to_thread(self._dashscope_embed, texts)
        return [self._local_embed(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_documents([text]))[0]

    def _dashscope_embed(self, texts: list[str]) -> list[list[float]]:
        import dashscope

        vectors: list[list[float]] = []
        for start in range(0, len(texts), 10):
            response = dashscope.TextEmbedding.call(
                api_key=self.settings.dashscope_api_key,
                model=self.settings.embedding_model,
                input=texts[start : start + 10],
            )
            if response.status_code != 200:
                raise RuntimeError(f"DashScope embedding error: {response.code} {response.message}")
            vectors.extend(item["embedding"] for item in response.output["embeddings"])
        return vectors

    def _local_embed(self, text: str) -> list[float]:
        vector = [0.0] * self.local_dimension
        tokens = re.findall(r"[A-Za-z]+\d*|\d+(?:\.\d+)?|[\u4e00-\u9fff]", text.lower())
        for token in tokens:
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest, "big") % self.local_dimension
            sign = 1.0 if digest[0] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector)) or 1.0
        return [value / norm for value in vector]

