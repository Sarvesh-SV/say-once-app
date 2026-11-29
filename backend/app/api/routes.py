from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app.api.deps import AppContainer, get_container, get_current_user, require_owner
from app.auth import SessionUser, create_access_token
from app.db.models import ItemCategory
from app.db.repository import RepositoryError
from app.manage.importer import import_catalog_csv
from app.nlp.normaliser import ensure_latin_transliteration, is_partial_word, normalise_text
from app.nlp.quantities import infer_item_category, normalise_unit
from app.schemas import ClassifiedChoice

router = APIRouter(prefix="/api")


# ----------------------------------------------------------------------
# Request Schemas
# ----------------------------------------------------------------------
class CreateShopRequest(BaseModel):
    shop_name: str = Field(..., min_length=1)
    city: str = ""
    language: str = "hi"
    upi_id: str = ""
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class JoinShopRequest(BaseModel):
    shop_code: str = Field(..., min_length=3)
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class LoginRequest(BaseModel):
    shop_code: str = Field(..., min_length=3)
    username: str = Field(..., min_length=1)
    password: str = Field(..., min_length=1)


class UiCreditChoice(BaseModel):
    customer_id: int | None = None
    customer_name: str | None = None


class TurnJsonRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1)
    mode: Literal["new_bill", "manage"] = "new_bill"
    text: str | None = None
    ui_action: Literal["confirm", "cancel", "bill_pay"] | None = None
    ui_choices: list[ClassifiedChoice] | None = None
    ui_credit: UiCreditChoice | None = None


class CreateItemRequest(BaseModel):
    name: str = Field(..., min_length=1)
    category: ItemCategory | None = None
    pack_size: str = ""
    unit: str = "pcs"
    price: float = Field(..., ge=0)
    stock: float | None = Field(default=None, ge=0)
    total_units: float | None = Field(default=None, ge=0)
    units_sold: float = Field(default=0.0, ge=0)
    available_units: float | None = Field(default=None, ge=0)
    aliases: list[str] = Field(default_factory=list)


class UpdateItemRequest(BaseModel):
    name: str | None = None
    category: ItemCategory | None = None
    pack_size: str | None = None
    unit: str | None = None
    price: float | None = Field(default=None, ge=0)
    stock: float | None = Field(default=None, ge=0)
    clear_stock: bool = False
    total_units: float | None = Field(default=None, ge=0)
    clear_total_units: bool = False
    units_sold: float | None = Field(default=None, ge=0)
    available_units: float | None = Field(default=None, ge=0)
    clear_available_units: bool = False


class MergeItemsRequest(BaseModel):
    source_item_id: int
    target_item_id: int


class AddAliasRequest(BaseModel):
    spoken: str = Field(..., min_length=1)
    lang: str = "hi"


class ImportCsvTextRequest(BaseModel):
    csv_text: str = Field(..., min_length=1)


class UpdateSettingsRequest(BaseModel):
    name: str | None = None
    city: str | None = None
    language: str | None = None
    upi_id: str | None = None


class CreateCustomerRequest(BaseModel):
    name: str = Field(..., min_length=1)
    phone: str = ""
    outstanding_amount: float = Field(default=0.0, ge=0)


class UpdateCustomerRequest(BaseModel):
    name: str | None = None
    phone: str | None = None


class CustomerPaymentRequest(BaseModel):
    amount: float = Field(..., gt=0)
    note: str = ""


class AssignTransactionCreditRequest(BaseModel):
    customer_id: int | None = None
    customer_name: str | None = None
    phone: str = ""


# ----------------------------------------------------------------------
# Health & Auth
# ----------------------------------------------------------------------
@router.get("/health")
def health(container: AppContainer = Depends(get_container)):
    return {
        "status": "ok",
        "llm_provider": container.settings.llm_provider,
        "embedding_provider": container.settings.embedding_provider,
    }


@router.post("/auth/create-shop")
def create_shop(
    body: CreateShopRequest,
    container: AppContainer = Depends(get_container),
):
    shop, session = container.repo.create_shop(
        shop_name=body.shop_name,
        city=body.city,
        language=body.language,
        upi_id=body.upi_id,
        username=body.username,
        password=body.password,
    )
    token = create_access_token(session, container.settings)
    return {"token": token, "shop": shop.model_dump(), "user": session.model_dump()}


@router.post("/auth/join")
def join_shop(
    body: JoinShopRequest,
    container: AppContainer = Depends(get_container),
):
    shop, session = container.repo.join_shop(
        shop_code=body.shop_code,
        username=body.username,
        password=body.password,
    )
    token = create_access_token(session, container.settings)
    return {"token": token, "shop": shop.model_dump(), "user": session.model_dump()}


@router.post("/auth/login")
def login(
    body: LoginRequest,
    container: AppContainer = Depends(get_container),
):
    shop, session = container.repo.login(
        shop_code=body.shop_code,
        username=body.username,
        password=body.password,
    )
    token = create_access_token(session, container.settings)
    return {"token": token, "shop": shop.model_dump(), "user": session.model_dump()}


@router.get("/auth/me")
def get_me(
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    shop = container.repo.get_shop(user.shop_id)
    return {"shop": shop.model_dump(), "user": user.model_dump()}


# ----------------------------------------------------------------------
# Voice / Text Turn & Session Draft
# ----------------------------------------------------------------------
@router.post("/turn")
async def voice_or_text_turn(
    session_id: str = Form("default"),
    mode: Literal["new_bill", "manage"] = Form("new_bill"),
    text: str | None = Form(None),
    ui_action: Literal["confirm", "cancel", "bill_pay"] | None = Form(None),
    audio_format: Literal["wav", "mp3", "webm", "ogg"] = Form("wav"),
    audio: UploadFile | None = File(None),
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    audio_bytes: bytes | None = None
    if audio is not None:
        # Read directly into memory and discard after classify; never store audio
        audio_bytes = await audio.read()
        print("Received Audio Bytes")
        if len(audio_bytes) == 0:
            print ("Audio is not none")
            audio_bytes = None
        if audio.filename and "." in audio.filename:
            ext = audio.filename.rsplit(".", 1)[-1].lower()
            if ext in ("wav", "mp3", "webm", "ogg"):
                audio_format = ext  # type: ignore[assignment]
                print(f"audio filename: {audio.filename}")
        if audio_bytes is not None and container.settings.debug_save_audio_dir:
            debug_dir = Path(container.settings.debug_save_audio_dir)
            debug_dir.mkdir(parents=True, exist_ok=True)
            ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_%f")
            debug_path = debug_dir / f"{ts}_{user.shop_code}_{session_id}.{audio_format}"
            debug_path.write_bytes(audio_bytes)
            print(f"[DEBUG AUDIO] Saved {len(audio_bytes)} bytes ({audio_format}) -> {debug_path.resolve()}")

    if mode == "manage" and text and not audio_bytes and ui_action is None:
        shop = container.repo.get_shop(user.shop_id)
        m_res = container.manage_agent.run(
            shop_id=user.shop_id,
            user_id=user.user_id,
            role=user.role,
            request_text=text,
            language=shop.language,
        )
        return {
            "thread_id": f"{user.shop_code}:manage:{session_id}",
            "phase": "manage",
            "language": shop.language,
            "transcript": text,
            "reply": m_res.get("reply", ""),
            "draft_lines": [],
            "open_questions": [],
            "total_amount": 0.0,
            "committed_transaction": None,
            "learned_aliases": [],
            "manage_response": m_res,
        }

    return container.billing_graph.run_turn(
        shop_id=user.shop_id,
        user_id=user.user_id,
        shop_code=user.shop_code,
        session_id=session_id,
        mode=mode,
        text=text,
        audio_bytes=audio_bytes,
        audio_format=audio_format,
        ui_action=ui_action,
    )


@router.post("/turn/json")
def turn_json(
    body: TurnJsonRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    if body.mode == "manage" and body.text and body.ui_action is None:
        shop = container.repo.get_shop(user.shop_id)
        m_res = container.manage_agent.run(
            shop_id=user.shop_id,
            user_id=user.user_id,
            role=user.role,
            request_text=body.text,
            language=shop.language,
        )
        return {
            "thread_id": f"{user.shop_code}:manage:{body.session_id}",
            "phase": "manage",
            "language": shop.language,
            "transcript": body.text,
            "reply": m_res.get("reply", ""),
            "draft_lines": [],
            "open_questions": [],
            "total_amount": 0.0,
            "committed_transaction": None,
            "learned_aliases": [],
            "manage_response": m_res,
        }

    return container.billing_graph.run_turn(
        shop_id=user.shop_id,
        user_id=user.user_id,
        shop_code=user.shop_code,
        session_id=body.session_id,
        mode=body.mode,
        text=body.text,
        ui_action=body.ui_action,
        ui_choices=[c.model_dump() for c in body.ui_choices] if body.ui_choices else None,
        ui_credit=body.ui_credit.model_dump() if body.ui_credit else None,
    )


@router.get("/session/{mode}/{session_id}")
def get_session(
    mode: Literal["new_bill", "manage"],
    session_id: str,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return container.billing_graph.get_session_state(
        shop_code=user.shop_code, mode=mode, session_id=session_id
    )


@router.post("/manage/confirm/{action_id}")
def confirm_manage_action(
    action_id: str,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return container.manage_agent.confirm_action(
        shop_id=user.shop_id, user_id=user.user_id, action_id=action_id
    )


@router.post("/manage/cancel/{action_id}")
def cancel_manage_action(
    action_id: str,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return container.manage_agent.cancel_action(
        shop_id=user.shop_id, action_id=action_id
    )


# ----------------------------------------------------------------------
# Inventory & Aliases
# ----------------------------------------------------------------------
@router.get("/inventory")
def list_inventory(
    search: str | None = Query(default=None),
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    items = container.repo.list_items(user.shop_id, search=search)
    aliases = container.repo.list_aliases(user.shop_id)
    aliases_by_item: dict[int, list[dict]] = {}
    for a in aliases:
        aliases_by_item.setdefault(a.item_id, []).append(a.model_dump())
    return {
        "items": [
            {**it.model_dump(), "aliases": aliases_by_item.get(it.id, [])}
            for it in items
        ]
    }


@router.post("/inventory")
def create_inventory_item(
    body: CreateItemRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    norm_unit = normalise_unit(body.unit)
    effective_stock = (
        body.available_units if body.available_units is not None else body.stock
    )
    item = container.repo.create_item(
        user.shop_id,
        name=body.name,
        category=infer_item_category(body.category, norm_unit, body.pack_size),
        pack_size=body.pack_size,
        unit=norm_unit,
        price=body.price,
        stock=effective_stock,
        total_units=body.total_units,
        units_sold=body.units_sold,
        changed_by=user.user_id,
        source="manual",
    )
    created_aliases = []
    for raw_al in [body.name, *body.aliases]:
        folded = normalise_text(raw_al)
        if folded and not is_partial_word(raw_al):
            al, created = container.repo.add_alias(
                user.shop_id,
                item_id=item.id,
                spoken=raw_al,
                transliterated=ensure_latin_transliteration(raw_al),
                folded=folded,
                source="import",
            )
            if created and al is not None:
                created_aliases.append(al)
    container.resolver.warm_records(items=[item], aliases=created_aliases)
    return item.model_dump()


@router.patch("/inventory/{item_id}")
def update_inventory_item(
    item_id: int,
    body: UpdateItemRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    effective_stock = (
        body.available_units if body.available_units is not None else body.stock
    )
    effective_clear_stock = body.clear_available_units or body.clear_stock
    item = container.repo.update_item(
        user.shop_id,
        item_id,
        name=body.name,
        category=body.category,
        pack_size=body.pack_size,
        unit=normalise_unit(body.unit) if body.unit is not None else None,
        price=body.price,
        stock=effective_stock,
        clear_stock=effective_clear_stock,
        total_units=body.total_units,
        clear_total_units=body.clear_total_units,
        units_sold=body.units_sold,
        changed_by=user.user_id,
        source="manual",
    )
    if body.name is not None:
        container.resolver.warm_records(items=[item])
    return item.model_dump()


@router.delete("/inventory/{item_id}")
def delete_inventory_item(
    item_id: int,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    container.repo.delete_item(user.shop_id, item_id)
    return {"deleted_item_id": item_id}


@router.post("/inventory/merge")
def merge_inventory_items(
    body: MergeItemsRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    merged = container.repo.merge_items(
        user.shop_id,
        source_item_id=body.source_item_id,
        target_item_id=body.target_item_id,
    )
    return merged.model_dump()


@router.post("/inventory/import")
async def import_inventory_csv_endpoint(
    file: UploadFile | None = File(None),
    csv_text: str | None = Form(None),
    user: SessionUser = Depends(require_owner),
    container: AppContainer = Depends(get_container),
):
    raw_csv = csv_text or ""
    if file is not None:
        raw_csv = (await file.read()).decode("utf-8-sig")
    if not raw_csv.strip():
        raise HTTPException(status_code=400, detail="CSV file or csv_text is required")
    summary = import_catalog_csv(
        container.repo,
        shop_id=user.shop_id,
        csv_text=raw_csv,
        changed_by=user.user_id,
    )
    container.resolver.warm_shop(user.shop_id)
    return summary


@router.post("/inventory/{item_id}/aliases")
def add_item_alias_endpoint(
    item_id: int,
    body: AddAliasRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    spoken = body.spoken.strip()
    folded = normalise_text(spoken)
    if not folded or is_partial_word(spoken):
        raise HTTPException(
            status_code=400,
            detail="Alias is too generic/partial or empty; use a specific item name",
        )
    alias, created = container.repo.add_alias(
        user.shop_id,
        item_id=item_id,
        spoken=spoken,
        transliterated=ensure_latin_transliteration(spoken),
        folded=folded,
        lang=body.lang,
        source="import",
    )
    if not created and alias and alias.item_id != item_id:
        raise HTTPException(status_code=409, detail="Alias already mapped to another item")
    if created and alias is not None:
        container.resolver.warm_records(aliases=[alias])
    return {"alias": alias.model_dump() if alias else None, "created": created}


@router.delete("/aliases/{alias_id}")
def remove_alias_endpoint(
    alias_id: int,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    container.repo.remove_alias(user.shop_id, alias_id)
    return {"removed_alias_id": alias_id}


# ----------------------------------------------------------------------
# Sales & Settings
# ----------------------------------------------------------------------
@router.get("/sales/summary")
def sales_summary(
    days: int = Query(default=1, ge=1, le=365),
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return container.repo.get_sales_summary(user.shop_id, days=days)


@router.get("/sales/transactions")
def sales_transactions(
    limit: int = Query(default=50, ge=1, le=200),
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    txs = container.repo.list_transactions(user.shop_id, limit=limit)
    return {"transactions": [t.model_dump() for t in txs]}


@router.get("/settings")
def get_settings_endpoint(
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    return container.repo.get_shop(user.shop_id).model_dump()


@router.patch("/settings")
def update_settings_endpoint(
    body: UpdateSettingsRequest,
    user: SessionUser = Depends(require_owner),
    container: AppContainer = Depends(get_container),
):
    shop = container.repo.update_shop_settings(
        user.shop_id,
        name=body.name,
        city=body.city,
        language=body.language,
        upi_id=body.upi_id,
    )
    return shop.model_dump()


# ----------------------------------------------------------------------
# Customer Credit Management & Bill Payment / Credit Assignment
# ----------------------------------------------------------------------
@router.get("/customers")
def list_customers_endpoint(
    search: str | None = Query(default=None),
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    customers = container.repo.list_customers(user.shop_id, search=search)
    summary = container.repo.get_customer_credit_summary(user.shop_id)
    return {
        "customers": [c.model_dump() for c in customers],
        "summary": summary,
    }


@router.post("/customers")
def create_customer_endpoint(
    body: CreateCustomerRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    cust = container.repo.create_customer(
        user.shop_id,
        name=body.name,
        phone=body.phone,
        outstanding_amount=body.outstanding_amount,
        user_id=user.user_id,
    )
    return cust.model_dump()


@router.get("/customers/{customer_id}")
def get_customer_detail_endpoint(
    customer_id: int,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    cust = container.repo.get_customer(user.shop_id, customer_id)
    ledger = container.repo.list_customer_ledger(user.shop_id, customer_id)
    txs = container.repo.list_customer_transactions(user.shop_id, customer_id)
    return {
        "customer": cust.model_dump(),
        "ledger": [e.model_dump() for e in ledger],
        "transactions": [t.model_dump() for t in txs],
    }


@router.patch("/customers/{customer_id}")
def update_customer_endpoint(
    customer_id: int,
    body: UpdateCustomerRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    cust = container.repo.update_customer(
        user.shop_id,
        customer_id,
        name=body.name,
        phone=body.phone,
    )
    return cust.model_dump()


@router.delete("/customers/{customer_id}")
def delete_customer_endpoint(
    customer_id: int,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    container.repo.delete_customer(user.shop_id, customer_id)
    return {"deleted_customer_id": customer_id}


@router.post("/customers/{customer_id}/pay")
def pay_customer_credit_endpoint(
    customer_id: int,
    body: CustomerPaymentRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    cust, entry = container.repo.record_customer_payment(
        user.shop_id,
        customer_id=customer_id,
        amount=body.amount,
        note=body.note,
        user_id=user.user_id,
    )
    return {"customer": cust.model_dump(), "entry": entry.model_dump()}


@router.post("/transactions/{transaction_id}/pay")
def mark_transaction_paid_endpoint(
    transaction_id: int,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    tx = container.repo.mark_transaction_paid(
        user.shop_id, transaction_id=transaction_id
    )
    return {"transaction": tx.model_dump()}


@router.post("/transactions/{transaction_id}/credit")
def assign_transaction_credit_endpoint(
    transaction_id: int,
    body: AssignTransactionCreditRequest,
    user: SessionUser = Depends(get_current_user),
    container: AppContainer = Depends(get_container),
):
    cust_id = body.customer_id
    if cust_id is None:
        raw_name = (body.customer_name or "").strip()
        if not raw_name:
            raise HTTPException(
                status_code=400, detail="customer_id or customer_name is required"
            )
        exact, _ = container.repo.find_customer_candidates(user.shop_id, raw_name)
        if exact is not None:
            cust_id = exact.id
        else:
            created = container.repo.create_customer(
                user.shop_id,
                name=raw_name,
                phone=body.phone,
                user_id=user.user_id,
            )
            cust_id = created.id

    tx, cust = container.repo.assign_transaction_credit(
        user.shop_id,
        transaction_id=transaction_id,
        customer_id=cust_id,
        user_id=user.user_id,
    )
    return {"transaction": tx.model_dump(), "customer": cust.model_dump()}
