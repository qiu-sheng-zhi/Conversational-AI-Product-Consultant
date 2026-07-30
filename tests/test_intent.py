import pytest

from app.core.config import Settings
from app.services.llm import LLMService


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("A100 和 A200 有什么区别？", "product_compare"),
        ("预算五千，冷链仓库推荐哪款？", "recommendation"),
        ("帮我规划一套设备上云方案", "solution"),
        ("G500 支持哪些协议？", "product_query"),
    ],
)
async def test_local_intent_classifier(query: str, expected: str) -> None:
    service = LLMService(Settings(llm_provider="local"))
    result = await service.classify_intent(query)
    assert result.intent == expected
    assert 0 <= result.confidence <= 1


@pytest.mark.asyncio
async def test_intent_extracts_models_and_budget() -> None:
    service = LLMService(Settings(llm_provider="local"))
    result = await service.classify_intent("预算 5000，比较 HT-A100 和 HT-A200")
    assert result.slots["budget"] == 5000
    assert result.slots["products"] == ["HT-A100", "HT-A200"]

