import asyncio
import json
import logging
import re
from typing import Any

from langchain_core.documents import Document

from app.core.config import Settings
from app.schemas.chat import IntentResult

logger = logging.getLogger(__name__)

PRODUCT_MODEL_PATTERN = r"(?<![A-Za-z0-9])([A-Za-z]{1,8}(?:[-_][A-Za-z]{1,8})?[-_]?\d{2,8}[A-Za-z0-9-]*)"

INTENT_SYSTEM_PROMPT = """你是企业产品咨询系统的意图分类器。只能返回合法 JSON，不要输出 Markdown。
JSON 格式：{"intent":"...","slots":{},"confidence":0.0}
intent 只能是 product_query/product_compare/recommendation/solution/smalltalk/unknown。
识别产品型号、品类、预算、场景、参数名等槽位。
示例：
用户：A100 和 A200 的功耗有什么区别？
输出：{"intent":"product_compare","slots":{"products":["A100","A200"],"parameters":["功耗"]},"confidence":0.98}
用户：预算五千，仓库盘点用，推荐一款。
输出：{"intent":"recommendation","slots":{"budget":5000,"scenarios":["仓库盘点"]},"confidence":0.96}
用户：帮我做一套冷链仓储采集方案。
输出：{"intent":"solution","slots":{"scenarios":["冷链仓储"]},"confidence":0.96}
"""

ANSWER_SYSTEM_PROMPT = """你是严谨的企业产品顾问。必须遵守：
1. 只依据给定资料和工具结果回答，禁止编造型号、参数、价格或兼容性。
2. 在生成完整回答后在最后标注来源应用，如参考文档：[1]；资料无答案时明确说“现有资料中未找到”，并建议人工确认。
3. 区分事实和建议；推荐时说明匹配理由、限制条件和待确认项。
4. 回答简洁、结构清晰，使用中文。
"""


class LLMService:
    def __init__(self, settings: Settings):
        self.settings = settings

    @property
    def enabled(self) -> bool:
        return self.settings.llm_provider == "dashscope" and bool(self.settings.dashscope_api_key)

    async def complete(self, system: str, prompt: str, *, temperature: float = 0.0) -> str:
        if not self.enabled:
            return ""
        return await asyncio.to_thread(self._dashscope_complete, system, prompt, temperature)

    def _dashscope_complete(self, system: str, prompt: str, temperature: float) -> str:
        import dashscope

        response = dashscope.Generation.call(
            api_key=self.settings.dashscope_api_key,
            model=self.settings.chat_model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            result_format="message",
            temperature=temperature,
        )
        if response.status_code != 200:
            raise RuntimeError(f"DashScope error: {response.code} {response.message}")
        return response.output.choices[0].message.content.strip()

    async def classify_intent(self, query: str) -> IntentResult:
        if self.enabled:
            try:
                raw = await self.complete(INTENT_SYSTEM_PROMPT, query)
                payload = json.loads(self._extract_json(raw))
                return IntentResult.model_validate(payload)
            except Exception as exc:
                logger.warning("Structured intent classification failed, using rules: %s", exc)
        return self._rule_intent(query)

    @staticmethod
    def _extract_json(text: str) -> str:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            raise ValueError("No JSON object returned")
        return match.group(0)

    @staticmethod
    def _extract_slots(query: str) -> dict[str, Any]:
        slots: dict[str, Any] = {}
        models = re.findall(PRODUCT_MODEL_PATTERN, query)
        if models:
            slots["products"] = list(dict.fromkeys(model.upper() for model in models))
        budget = re.search(r"(?:预算|不超过|以内|低于)\s*(\d+(?:\.\d+)?)\s*(万|千|元)?", query)
        if budget:
            value = float(budget.group(1))
            multiplier = {"万": 10000, "千": 1000}.get(budget.group(2), 1)
            slots["budget"] = value * multiplier
        parameter_words = ["功耗", "尺寸", "重量", "精度", "接口", "温度", "续航", "价格", "防护等级"]
        parameters = [word for word in parameter_words if word in query]
        if parameters:
            slots["parameters"] = parameters
        scenarios = [
            word
            for word in ["仓储", "冷链", "物流", "制造", "户外", "巡检", "零售", "医疗", "办公室"]
            if word in query
        ]
        if scenarios:
            slots["scenarios"] = scenarios
        return slots

    @classmethod
    def _rule_intent(cls, query: str) -> IntentResult:
        text = query.strip().lower()
        slots = cls._extract_slots(query)
        if re.search(r"对比|比较|区别|差异|哪个好|vs| versus ", text):
            return IntentResult(intent="product_compare", slots=slots, confidence=0.9)
        if re.search(r"推荐|选型|选择|哪款|适合我|预算", text):
            return IntentResult(intent="recommendation", slots=slots, confidence=0.9)
        if re.search(r"方案|部署|规划|架构|怎么搭配", text):
            return IntentResult(intent="solution", slots=slots, confidence=0.86)
        if re.search(r"参数|规格|支持|是否|怎么用|是什么|多少钱|产品|型号", text) or slots.get("products"):
            return IntentResult(intent="product_query", slots=slots, confidence=0.82)
        if re.search(r"你好|您好|谢谢|再见|你是谁", text):
            return IntentResult(intent="smalltalk", slots=slots, confidence=0.99)
        return IntentResult(intent="unknown", slots=slots, confidence=0.45)

    async def rewrite_query(
        self,
        query: str,
        recent_messages: list[dict[str, Any]],
        summary: str = "",
        profile: dict[str, Any] | None = None,
    ) -> str:
        profile = profile or {}
        needs_context = re.search(
            r"它|这个|那个|这款|上述|前者|后者|推荐|预算|适合|方案|继续|还有|再",
            query,
        )
        if not needs_context or not (recent_messages or summary or profile):
            return query
        history = "\n".join(f"{m['role']}: {m['content']}" for m in recent_messages[-6:])
        profile_text = json.dumps(profile, ensure_ascii=False)
        if self.enabled:
            prompt = (
                f"对话摘要：{summary}\n关键事实：{profile_text}\n"
                f"最近对话：\n{history}\n当前问题：{query}\n"
                "只使用已有上下文补全当前问题，改写为独立问题："
            )
            rewritten = await self.complete("仅消解指代，不添加新事实，只输出改写后的问题。", prompt)
            if rewritten:
                return rewritten
        product_mentions = re.findall(PRODUCT_MODEL_PATTERN, history)
        if not product_mentions:
            product_mentions = [str(item) for item in profile.get("products", [])]
        if product_mentions:
            return f"关于产品 {product_mentions[-1]}，{query}"
        if recent_messages:
            return f"结合最近对话“{recent_messages[-1]['content']}”，{query}"
        if summary:
            return f"结合会话摘要“{summary}”，{query}"
        return query

    async def answer(
        self,
        query: str,
        documents: list[Document],
        *,
        tool_context: str = "",
        intent: str = "product_query",
    ) -> str:
        context_parts = []
        for index, document in enumerate(documents, 1):
            metadata = document.metadata
            source = metadata.get("source", "未知来源")
            page = metadata.get("page")
            label = f"{source} 第{page}页" if page is not None else source
            context_parts.append(f"[{index}] 来源：{label}\n{document.page_content}")
        context = "\n\n".join(context_parts)
        if self.enabled:
            prompt = (
                f"用户问题：{query}\n意图：{intent}\n\n资料：\n{context or '无'}"
                f"\n\n工具结果：\n{tool_context or '无'}\n\n请回答："
            )
            result = await self.complete(ANSWER_SYSTEM_PROMPT, prompt, temperature=0.0)
            if result:
                return result
        return self._grounded_local_answer(query, documents, tool_context)

    @staticmethod
    def _grounded_local_answer(query: str, documents: list[Document], tool_context: str) -> str:
        if not documents and not tool_context:
            return "现有资料中未找到与该问题直接相关的信息。建议补充产品型号、使用场景或预算，或转人工顾问进一步确认。"
        parts = ["根据现有产品资料："]
        if tool_context:
            parts.append(tool_context)
        for index, document in enumerate(documents[:3], 1):
            content = re.sub(r"\s+", " ", document.page_content).strip()
            parts.append(f"- {content[:260]}{'…' if len(content) > 260 else ''} [{index}]")
        parts.append("以上结论仅基于当前知识库；涉及最终选型、价格和兼容性时建议人工复核。")
        return "\n".join(parts)

    async def summarize(self, previous: str, messages: list[dict[str, Any]]) -> str:
        transcript = "\n".join(f"{item['role']}: {item['content']}" for item in messages)
        if self.enabled:
            result = await self.complete(
                "压缩对话并结构化保留：用户身份、场景、预算、硬性参数、产品偏好、已比较型号、未解决问题等关键字段。不得编造。",
                f"已有摘要：{previous}\n新增对话：\n{transcript}",
            )
            if result:
                return result
        return (previous + "\n" + transcript)[-3000:].strip()
