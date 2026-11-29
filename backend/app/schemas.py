from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field, field_validator


IntentType = Literal[
    "new_bill",
    "answer",
    "edit",
    "confirm",
    "cancel",
    "bill_pay",
    "add_to_credit",
    "manage",
    "unclear",
]

PriceBasis = Literal["per_unit", "total", "unclear"]
EditOp = Literal["set_qty", "set_price", "remove"]
ItemCategory = Literal["loose", "packaged", "counted"]


class ClassifiedItem(BaseModel):
    """Single line item extracted from voice or text."""

    spoken: str = Field(..., min_length=1, description="Item spoken in native script")
    transliterated: str = Field(
        ...,
        min_length=1,
        description="Latin transliteration; keep brand names in original English spelling",
    )
    english: str | None = Field(default=None, description="Canonical English item name if known")
    category: ItemCategory | None = Field(
        default=None,
        description="loose (by weight/volume), packaged (fixed-pack SKU), or counted (whole piece/dozen)",
    )
    pack_size: str | None = Field(
        default=None,
        description="Fixed pack size for packaged SKUs, e.g. '70g', '140g', '1L'",
    )
    qty: float | None = Field(default=None, gt=0)
    unit: str | None = Field(default=None)
    inline_price: float | None = Field(default=None, gt=0)
    inline_price_basis: PriceBasis = Field(default="unclear")

    @field_validator("transliterated")
    @classmethod
    def ensure_latin_transliterated(cls, v: str) -> str:
        from app.nlp.normaliser import ensure_latin_transliteration

        converted = ensure_latin_transliteration(v)
        if not converted:
            raise ValueError("transliterated must not be empty")
        return converted

    @field_validator("inline_price_basis", mode="before")
    @classmethod
    def coerce_null_inline_basis(cls, v):
        return "unclear" if v is None else v


class ClassifiedAnswer(BaseModel):
    """User answer supplying a price for an unresolved bill line."""

    line_id: str = Field(..., min_length=1)
    price: float = Field(..., gt=0)
    basis: PriceBasis = Field(default="unclear")

    @field_validator("basis", mode="before")
    @classmethod
    def coerce_null_basis(cls, v):
        return "unclear" if v is None else v


class ClassifiedChoice(BaseModel):
    """User choice disambiguating candidate matches for a bill line."""

    line_id: str = Field(..., min_length=1)
    item_id: int | None = Field(
        default=None,
        description="Chosen catalog item ID, or null if user says it is a new item",
    )


class ClassifiedInventorySync(BaseModel):
    """User decision whether a bill price edit should also update catalog inventory."""

    line_id: str = Field(..., min_length=1)
    update_inventory: bool


class ClassifiedEdit(BaseModel):
    """User edit on an existing draft line."""

    line_id: str = Field(..., min_length=1)
    op: EditOp
    value: float | None = Field(default=None)

    @field_validator("value")
    @classmethod
    def validate_value_for_op(cls, v: float | None, info) -> float | None:
        op = info.data.get("op")
        if op in ("set_qty", "set_price") and (v is None or v <= 0):
            raise ValueError(f"value must be > 0 for op={op}")
        return v


class ClassifyOutput(BaseModel):
    """Structured output returned by the single Multimodal classify LLM call."""

    intent: IntentType
    transcript: str = Field(default="")
    language: str | None = Field(
        default=None,
        description="ISO-like language code spoken by user, e.g. 'hi', 'en', 'mr', 'ta'",
    )
    items: list[ClassifiedItem] = Field(default_factory=list)
    answers: list[ClassifiedAnswer] = Field(default_factory=list)
    choices: list[ClassifiedChoice] = Field(default_factory=list)
    inventory_syncs: list[ClassifiedInventorySync] = Field(default_factory=list)
    edits: list[ClassifiedEdit] = Field(default_factory=list)
    customer_name: str | None = Field(default=None)
    customer_id: int | None = Field(default=None)
    create_new_customer: bool = Field(default=False)
    manage_request: str | None = Field(default=None)


class DraftLineSummary(BaseModel):
    """Compact draft line representation passed in classify context."""

    line_id: str
    spoken: str
    transliterated: str
    item_id: int | None = None
    item_name: str | None = None
    category: ItemCategory = "loose"
    pack_size: str = ""
    qty: float = 1.0
    unit: str = "pcs"
    unit_price: float | None = None
    status: Literal[
        "resolved",
        "needs_choice",
        "needs_price",
        "needs_basis",
        "needs_qty",
        "needs_inventory_confirm",
        "unresolved",
    ] = "unresolved"


class OpenQuestionSummary(BaseModel):
    """Open question context passed to classify so answers map to line IDs."""

    line_id: str
    kind: Literal[
        "choice",
        "price",
        "basis",
        "whole_qty",
        "inventory_price_sync",
        "confirm_fallback",
        "credit_customer",
    ]
    prompt: str
    candidates: list[dict[str, object]] = Field(default_factory=list)


class ClassifyContext(BaseModel):
    """Context injected into the classify LLM call."""

    mode: Literal["new_bill", "manage"] = "new_bill"
    phase: str = "idle"
    shop_language: str = "hi"
    draft_lines: list[DraftLineSummary] = Field(default_factory=list)
    open_questions: list[OpenQuestionSummary] = Field(default_factory=list)
    top_items: list[dict[str, object]] = Field(
        default_factory=list,
        description="Top shop items (id, name, category, pack_size, unit, price, aliases)",
    )
    customers: list[dict[str, object]] = Field(
        default_factory=list,
        description="Shop customers (id, name, phone, outstanding_amount) for credit assignment",
    )
    committed_transaction_id: int | None = None
    committed_total_amount: float | None = None


class ClassifyInput(BaseModel):
    """Input to the Multimodal classify call: audio bytes OR text, plus context."""

    text: str | None = None
    audio_bytes: bytes | None = None
    audio_format: Literal["wav", "mp3", "webm", "ogg"] = "wav"
    context: ClassifyContext = Field(default_factory=ClassifyContext)
    retry_reason: str | None = None


class QuestionPromptSpec(BaseModel):
    """Structured prompt specification for phrasing a single line's question in native language."""

    line_id: str
    kind: Literal[
        "choice",
        "price",
        "basis",
        "whole_qty",
        "inventory_price_sync",
        "confirm_fallback",
        "credit_customer",
    ]
    spoken: str
    category: ItemCategory = "loose"
    qty: float
    unit: str
    candidates: list[dict[str, object]] = Field(default_factory=list)
    inline_price: float | None = None
