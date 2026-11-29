from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


UserRole = Literal["owner", "staff"]
AliasSource = Literal["seed", "llm", "learned", "import"]
ItemCategory = Literal["loose", "packaged", "counted"]


class ShopRecord(BaseModel):
    id: int
    name: str
    city: str
    language: str
    upi_id: str
    shop_code: str
    created_at: str


class UserRecord(BaseModel):
    id: int
    shop_id: int
    username: str
    role: UserRole
    created_at: str


class ItemRecord(BaseModel):
    id: int
    shop_id: int
    name: str
    category: ItemCategory = "loose"
    pack_size: str = ""
    unit: str
    price: float
    stock: float | None = None
    total_units: float | None = None
    units_sold: float = 0.0
    available_units: float | None = None
    name_folded: str = ""
    name_spaced_folded: str = ""
    is_active: bool = True
    created_at: str = ""
    updated_at: str = ""


class AliasRecord(BaseModel):
    id: int
    shop_id: int
    item_id: int
    spoken: str
    transliterated: str
    folded: str
    lang: str
    source: AliasSource
    created_at: str = ""


class CommitLineInput(BaseModel):
    line_id: str | None = None
    item_id: int | None = None
    item_name: str
    spoken: str = ""
    category: ItemCategory = "loose"
    qty: float = Field(..., gt=0)
    unit: str
    unit_price: float = Field(..., ge=0)
    is_one_off: bool = False


class NewItemSeedInput(BaseModel):
    line_id: str
    name: str
    category: ItemCategory = "loose"
    pack_size: str = ""
    unit: str
    price: float = Field(..., ge=0)
    stock: float | None = None
    total_units: float | None = None
    spoken: str
    transliterated: str
    folded: str
    lang: str = "hi"
    source: AliasSource = "learned"


class AliasLearnInput(BaseModel):
    item_id: int
    spoken: str
    transliterated: str
    folded: str
    lang: str = "hi"
    source: AliasSource = "learned"


class TransactionLineRecord(BaseModel):
    id: int
    shop_id: int
    transaction_id: int
    item_id: int | None = None
    item_name: str
    spoken: str
    category: ItemCategory = "loose"
    qty: float
    unit: str
    unit_price: float
    line_total: float
    is_one_off: bool


class TransactionRecord(BaseModel):
    id: int
    shop_id: int
    user_id: int | None = None
    thread_id: str
    total_amount: float
    payment_status: str
    customer_id: int | None = None
    customer_name: str = ""
    created_at: str
    lines: list[TransactionLineRecord] = Field(default_factory=list)


class CustomerRecord(BaseModel):
    id: int
    shop_id: int
    customer_code: str
    name: str
    phone: str = ""
    purchase_count: int = 0
    outstanding_amount: float = 0.0
    total_purchased: float = 0.0
    created_at: str = ""
    updated_at: str = ""


class CustomerLedgerEntry(BaseModel):
    id: int
    shop_id: int
    customer_id: int
    transaction_id: int | None = None
    entry_type: Literal["credit_added", "payment_received"]
    amount: float
    note: str = ""
    created_by: int | None = None
    created_at: str = ""


class CommitResult(BaseModel):
    transaction: TransactionRecord
    created_items: list[ItemRecord] = Field(default_factory=list)
    learned_aliases: list[AliasRecord] = Field(default_factory=list)
    line_item_map: dict[str, int] = Field(default_factory=dict)
