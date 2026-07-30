from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ProductCreate(BaseModel):
    sku: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=255)
    brand: str = ""
    model: str = ""
    category: str
    description: str
    price: Decimal | None = None
    specifications: dict[str, Any] = Field(default_factory=dict)
    scenarios: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


class ProductRead(ProductCreate):
    model_config = ConfigDict(from_attributes=True)
    id: int
    enabled: bool


class ProductSearchResponse(BaseModel):
    items: list[ProductRead]
    next_cursor: int | None = None

