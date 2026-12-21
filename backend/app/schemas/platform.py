from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PlatformBase(BaseModel):
    platform_name: str
    status: bool = True


class PlatformCreate(PlatformBase):
    pass


class PlatformUpdate(BaseModel):
    platform_name: str | None = None
    status: bool | None = None


class PlatformRead(PlatformBase):
    model_config = ConfigDict(from_attributes=True)
    platform_id: int
    created_at: datetime
    updated_at: datetime


class PlatformAccountBase(BaseModel):
    platform_id: int
    account_identifier: str
    phone_number: str | None = None
    parent_email: str | None = None
    label: str | None = None
    status: bool = True


class PlatformAccountCreate(PlatformAccountBase):
    pass


class PlatformAccountUpdate(BaseModel):
    platform_id: int | None = None
    account_identifier: str | None = None
    phone_number: str | None = None
    parent_email: str | None = None
    label: str | None = None
    status: bool | None = None


class PlatformAccountRead(PlatformAccountBase):
    model_config = ConfigDict(from_attributes=True)
    account_id: int
    created_at: datetime
    updated_at: datetime
