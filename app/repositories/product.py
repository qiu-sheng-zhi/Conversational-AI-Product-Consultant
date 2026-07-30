from collections import defaultdict
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.product import Product


class ProductRepository:
    def __init__(self, db: AsyncSession):
        self.db = db

    async def get_by_skus(self, skus: list[str]) -> list[Product]:
        if not skus:
            return []
        result = await self.db.execute(
            select(Product).where(Product.sku.in_(skus), Product.enabled.is_(True))
        )
        products = list(result.scalars())
        order = {sku: index for index, sku in enumerate(skus)}
        return sorted(products, key=lambda product: order.get(product.sku, len(order)))

    async def search(
        self,
        *,
        keyword: str | None = None,
        category: str | None = None,
        limit: int = 20,
        after_id: int | None = None,
    ) -> tuple[list[Product], int | None]:
        query = select(Product).where(Product.enabled.is_(True))
        if category:
            query = query.where(Product.category == category)
        if keyword:
            pattern = f"%{keyword}%"
            query = query.where(
                or_(
                    Product.name.like(pattern),
                    Product.model.like(pattern),
                    Product.sku.like(pattern),
                    Product.description.like(pattern),
                )
            )
        if after_id is not None:
            query = query.where(Product.id > after_id)
        result = await self.db.execute(query.order_by(Product.id).limit(limit + 1))
        rows = list(result.scalars())
        has_more = len(rows) > limit
        rows = rows[:limit]
        return rows, rows[-1].id if has_more and rows else None

    async def recommend(self, slots: dict[str, Any], limit: int = 5) -> list[tuple[Product, float]]:
        category = slots.get("category")
        query = select(Product).where(Product.enabled.is_(True))
        if category:
            query = query.where(Product.category == category)
        result = await self.db.execute(query.limit(200))
        candidates = list(result.scalars())

        desired_terms: set[str] = set()
        for field in ("scenarios", "features", "tags"):
            value = slots.get(field, [])
            desired_terms.update(value if isinstance(value, list) else [str(value)])
        budget = slots.get("budget")
        scored: list[tuple[Product, float]] = []
        for product in candidates:
            score = 0.25 if category and product.category == category else 0.0
            haystack = " ".join(
                [product.name, product.description, *product.tags, *product.scenarios]
            ).lower()
            score += sum(0.18 for term in desired_terms if term and term.lower() in haystack)
            if budget and product.price is not None:
                try:
                    score += 0.25 if float(product.price) <= float(budget) else -0.2
                except (TypeError, ValueError):
                    pass
            scored.append((product, score))
        return sorted(scored, key=lambda item: (item[1], -item[0].id), reverse=True)[:limit]

    async def specification_matrix(self, skus: list[str]) -> dict[str, dict[str, Any]]:
        products = await self.get_by_skus(skus)
        matrix: dict[str, dict[str, Any]] = defaultdict(dict)
        for product in products:
            for key, value in product.specifications.items():
                matrix[key][product.sku] = value
            matrix["价格"][product.sku] = str(product.price) if product.price is not None else "未提供"
        return dict(matrix)

