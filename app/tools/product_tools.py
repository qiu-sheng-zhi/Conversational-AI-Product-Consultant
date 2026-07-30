import json
from typing import Any

from app.models.product import Product
from app.repositories.product import ProductRepository


def serialize_product(product: Product, score: float | None = None) -> dict[str, Any]:
    payload = {
        "sku": product.sku,
        "name": product.name,
        "brand": product.brand,
        "model": product.model,
        "category": product.category,
        "price": float(product.price) if product.price is not None else None,
        "description": product.description,
        "specifications": product.specifications,
        "scenarios": product.scenarios,
        "tags": product.tags,
    }
    if score is not None:
        payload["match_score"] = round(score, 4)
    return payload


class ProductTools:
    def __init__(self, repository: ProductRepository):
        self.repository = repository

    async def compare(self, slots: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
        skus = slots.get("products", [])
        if len(skus) < 2:
            return "参数对比需要至少两个明确的产品型号。", []
        products = await self.repository.get_by_skus(skus)
        if len(products) < 2:
            found = [product.sku for product in products]
            return f"数据库中仅找到型号：{found or '无'}，无法完成可靠对比。", []
        matrix = await self.repository.specification_matrix(skus)
        parameters = slots.get("parameters")
        if parameters:
            matrix = {key: value for key, value in matrix.items() if key in set(parameters) | {"价格"}}
        return "产品参数对比：\n" + json.dumps(matrix, ensure_ascii=False, indent=2), [
            serialize_product(product) for product in products
        ]

    async def recommend(self, slots: dict[str, Any]) -> tuple[str, list[dict[str, Any]]]:
        ranked = await self.repository.recommend(slots, limit=5)
        if not ranked:
            return "产品库中没有满足当前条件的候选产品。", []
        products = [serialize_product(product, score) for product, score in ranked]
        lines = [
            f"{index}. {product.name}（{product.sku}），匹配分 {score:.2f}"
            for index, (product, score) in enumerate(ranked, 1)
        ]
        return "候选产品：\n" + "\n".join(lines), products

