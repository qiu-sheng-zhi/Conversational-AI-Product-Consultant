from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.mysql import get_db
from app.repositories.product import ProductRepository
from app.schemas.product import ProductCreate, ProductRead, ProductSearchResponse

router = APIRouter(prefix="/products", tags=["产品目录"])


@router.get("", response_model=ProductSearchResponse)
async def search_products(
    keyword: str | None = Query(default=None, max_length=100),
    category: str | None = Query(default=None, max_length=128),
    limit: int = Query(default=20, ge=1, le=100),
    after_id: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db),
) -> ProductSearchResponse:
    items, next_cursor = await ProductRepository(db).search(
        keyword=keyword, category=category, limit=limit, after_id=after_id
    )
    return ProductSearchResponse(
        items=[ProductRead.model_validate(item) for item in items], next_cursor=next_cursor
    )


@router.post("", response_model=ProductRead, status_code=201)
async def create_product(
    payload: ProductCreate, db: AsyncSession = Depends(get_db)
) -> ProductRead:
    from app.models.product import Product

    product = Product(**payload.model_dump())
    db.add(product)
    await db.commit()
    await db.refresh(product)
    return ProductRead.model_validate(product)

