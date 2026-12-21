from datetime import datetime

from pydantic import BaseModel, ConfigDict


class BrandBase(BaseModel):
    brand_name: str
    status: bool = True


class BrandCreate(BrandBase):
    pass


class BrandUpdate(BaseModel):
    brand_name: str | None = None
    status: bool | None = None


class BrandRead(BrandBase):
    model_config = ConfigDict(from_attributes=True)
    brand_id: int
    created_at: datetime
    updated_at: datetime


class ModelBase(BaseModel):
    brand_id: int
    model_name: str
    model_code: str | None = None
    os: str | None = None
    product_type: str | None = None
    status: bool = True


class ModelCreate(ModelBase):
    pass


class ModelUpdate(BaseModel):
    brand_id: int | None = None
    model_name: str | None = None
    model_code: str | None = None
    os: str | None = None
    product_type: str | None = None
    status: bool | None = None


class ModelRead(ModelBase):
    model_config = ConfigDict(from_attributes=True)
    model_id: int
    created_at: datetime
    updated_at: datetime


class VariantBase(BaseModel):
    model_id: int
    variant_spec: str
    color: str
    sku: str | None = None
    status: bool = True


class VariantCreate(VariantBase):
    pass


class VariantUpdate(BaseModel):
    model_id: int | None = None
    variant_spec: str | None = None
    color: str | None = None
    sku: str | None = None
    status: bool | None = None


class VariantRead(VariantBase):
    model_config = ConfigDict(from_attributes=True)
    variant_id: int
    created_at: datetime
    updated_at: datetime
