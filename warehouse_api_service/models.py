from pydantic import BaseModel, Field


class ProductCreate(BaseModel):
    id: int = Field(..., example=1)
    name: str = Field(..., example="Ноутбук Lenovo ThinkPad")


class ReceiptCreate(BaseModel):
    name: str = Field(..., example="Ноутбук Lenovo ThinkPad")
    quantity: int = Field(..., example=10)


class WriteOffCreate(BaseModel):
    name: str = Field(..., example="Ноутбук Lenovo ThinkPad")
    quantity: int = Field(..., example=2)
