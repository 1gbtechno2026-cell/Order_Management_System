from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator


class PaymentCardCreate(BaseModel):
    card_label: str | None = None
    cardholder_name: str | None = None
    bank_id: int | None = None
    company_id: int | None = None
    card_number: str | None = None  # write-only; encrypted before storage, never echoed back
    parent_card_id: int | None = None
    is_floater: bool = False
    status: bool = True

    @field_validator("card_number")
    @classmethod
    def strip_spaces(cls, v: str | None) -> str | None:
        if v is None:
            return v
        digits = v.replace(" ", "").replace("-", "")
        if not digits.isdigit():
            raise ValueError("card_number must contain only digits")
        return digits


class PaymentCardUpdate(BaseModel):
    card_label: str | None = None
    cardholder_name: str | None = None
    bank_id: int | None = None
    company_id: int | None = None
    card_number: str | None = None
    parent_card_id: int | None = None
    is_floater: bool | None = None
    status: bool | None = None


class PaymentCardRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    card_id: int
    card_label: str | None
    cardholder_name: str | None
    bank_id: int | None
    bank_name: str | None = None
    company_id: int | None
    company_name: str | None = None
    card_last5: str | None
    # Whether /reveal has a real number to decrypt - see PaymentCard.has_full_number. A card
    # can have a card_last5 without this being true (identified only by a partially-masked
    # entry, never given its full number).
    has_full_number: bool = False
    parent_card_id: int | None
    parent_card_label: str | None = None
    is_floater: bool = False
    status: bool
    created_at: datetime
    updated_at: datetime
    # Set only on the create response, when this request actually inserted a new parent.
    new_parent_warning: str | None = None


class PaymentCardReveal(BaseModel):
    card_id: int
    card_number: str
