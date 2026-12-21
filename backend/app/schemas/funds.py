from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class CompanyBase(BaseModel):
    company_name: str
    gst_no: str | None = None
    status: bool = True


class CompanyCreate(CompanyBase):
    pass


class CompanyUpdate(BaseModel):
    company_name: str | None = None
    gst_no: str | None = None
    status: bool | None = None


class CompanyRead(CompanyBase):
    model_config = ConfigDict(from_attributes=True)
    company_id: int


class BankBase(BaseModel):
    bank_name: str
    status: bool = True


class BankCreate(BankBase):
    pass


class BankUpdate(BaseModel):
    bank_name: str | None = None
    status: bool | None = None


class BankRead(BankBase):
    model_config = ConfigDict(from_attributes=True)
    bank_id: int


class InwardFundBase(BaseModel):
    company_id: int
    bank_id: int
    payment_method_id: int
    card_id: int | None = None
    amount: Decimal
    fund_date: date
    reference_no: str | None = None
    remarks: str | None = None
    # The manually-entered starting balance for a bucket with no history yet - see
    # InwardFund.is_opening_balance.
    is_opening_balance: bool = False


class InwardFundCreate(InwardFundBase):
    pass


class InwardFundUpdate(BaseModel):
    company_id: int | None = None
    bank_id: int | None = None
    payment_method_id: int | None = None
    card_id: int | None = None
    amount: Decimal | None = None
    fund_date: date | None = None
    reference_no: str | None = None
    remarks: str | None = None
    is_opening_balance: bool | None = None


class InwardFundRead(InwardFundBase):
    model_config = ConfigDict(from_attributes=True)
    inward_id: int
    created_by: int
    created_at: datetime
    updated_at: datetime
    company_name: str | None = None
    bank_name: str | None = None
    method_name: str | None = None
    card_label: str | None = None


# --- balance breakdown tree (Company > Bank > Payment Mode [> Card, for non-pooled banks]) ---

class FundCardNode(BaseModel):
    label: str
    card_id: int | None
    inward: float
    consumed: float
    refunded: float
    balance: float


class FundModeNode(BaseModel):
    label: str
    payment_method_id: int
    inward: float
    consumed: float
    # Cancelled orders' amount in this bucket - excluded from `consumed` (a cancelled order's
    # payment is always refunded, so it's treated as never spent), shown here so that's a
    # visible figure rather than a silent adjustment to the balance.
    refunded: float
    balance: float
    # Only populated for a bank where cards are kept financially separate (everything except
    # ICICI - see fund_balance_breakdown) - one row per parent card, each with its own
    # inward/consumed/balance rather than sharing this Payment Mode's pooled figure.
    children: list[FundCardNode] = []


class FundBankNode(BaseModel):
    label: str
    bank_id: int
    inward: float
    consumed: float
    refunded: float
    balance: float
    children: list[FundModeNode]


class FundCompanyNode(BaseModel):
    label: str
    company_id: int
    inward: float
    consumed: float
    refunded: float
    balance: float
    children: list[FundBankNode]


# --- monthly statement tree (Company > Bank > Payment Mode [> Card]) - Opening/Inward/
# Consumed/Refunded/Closing for one calendar month, see analytics.py::monthly_fund_statement ---

class FundStatementCardNode(BaseModel):
    label: str
    card_id: int | None
    opening: float
    inward: float
    consumed: float
    refunded: float
    closing: float


class FundStatementModeNode(BaseModel):
    label: str
    payment_method_id: int
    opening: float
    inward: float
    consumed: float
    refunded: float
    closing: float
    children: list[FundStatementCardNode] = []


class FundStatementBankNode(BaseModel):
    label: str
    bank_id: int
    opening: float
    inward: float
    consumed: float
    refunded: float
    closing: float
    children: list[FundStatementModeNode]


class FundStatementCompanyNode(BaseModel):
    label: str
    company_id: int
    opening: float
    inward: float
    consumed: float
    refunded: float
    closing: float
    children: list[FundStatementBankNode]


# --- flat Company + Bank ledger (Phase 2 - orders/order_items schema) ---

class FundLedgerRow(BaseModel):
    company_id: int | None
    company_name: str | None
    bank_id: int | None
    bank_name: str | None
    deposited: float
    spent: float
    balance: float
