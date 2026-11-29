from __future__ import annotations

import re
import sqlite3
import threading
from typing import Any, Callable
import uuid

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from app.db.models import AliasLearnInput, CommitLineInput, NewItemSeedInput
from app.db.repository import KiranaRepository
from app.graph.pricing import (
    compute_draft_total,
    compute_line_pricing,
    recompute_line_total_from_catalog,
)
from app.graph.state import BillingState
from app.graph.templates import (
    format_ask_credit_customer_message,
    format_bill_paid_message,
    format_bill_presentation,
    format_cancelled_message,
    format_choice_summary,
    format_committed_message,
    format_confirm_blocked_message,
    format_credit_assigned_message,
    format_credit_cancelled_message,
    format_empty_confirm_message,
    format_no_bill_for_credit_message,
    format_unclear_message,
)
from app.llm.base import LLMClient
from app.nlp.normaliser import ensure_latin_transliteration, is_partial_word, normalise_text
from app.nlp.quantities import (
    extract_pack_size,
    infer_item_category,
    normalise_pack_size,
    normalise_unit,
    parse_indian_quantity,
    validate_category_qty,
)
from app.nlp.resolver import ItemResolver
from app.schemas import (
    ClassifyContext,
    ClassifyInput,
    ClassifyOutput,
    DraftLineSummary,
    OpenQuestionSummary,
    QuestionPromptSpec,
)

ManageRunner = Callable[[int, int, str, str], dict[str, Any]]


def _clean_customer_name(raw: str) -> str:
    """Strip common trailing credit/possessive filler words from spoken customer names."""
    text = " ".join((raw or "").strip().split())
    text = re.sub(r"'s\b", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"\b(?:credit|account|khata|khate|udhar|udhaar|ke|ka|ki|mein|me)\b",
        "",
        text,
        flags=re.IGNORECASE,
    )
    return " ".join(text.split()).strip(" ,.-")


def _build_new_item_name(ln: dict[str, Any]) -> str:
    """Build canonical display/catalog name for a new item, preserving pack_size for distinct packaged SKUs."""
    raw_base = ln.get("english") or ensure_latin_transliteration(ln["transliterated"]) or ln["transliterated"]
    base = raw_base.strip().title()
    pack = (ln.get("pack_size") or "").strip()
    if pack and extract_pack_size(base) != normalise_pack_size(pack):
        return f"{base} {pack}"
    return base


def _validate_classify_output(
    out: ClassifyOutput, state: BillingState
) -> str | None:
    """Return an error reason if LLM output is inconsistent with state, else None."""
    draft_lines = state.get("draft_lines") or []
    open_questions = state.get("open_questions") or []
    draft_ids = {ln["line_id"] for ln in draft_lines}
    open_ids = {q["line_id"] for q in open_questions}

    if out.intent == "new_bill" and not out.items:
        return "intent='new_bill' requires non-empty items"
    if out.intent == "answer":
        if any(q.get("kind") == "credit_customer" for q in open_questions):
            return "When open_questions has kind='credit_customer', use intent='add_to_credit' with customer_name or customer_id"
        if not out.answers and not out.choices and not out.inventory_syncs:
            return "intent='answer' requires answers, choices, or inventory_syncs"
        for a in out.answers:
            if a.line_id not in draft_ids and a.line_id not in open_ids:
                return f"answer references unknown line_id={a.line_id}"
        for c in out.choices:
            if c.line_id not in draft_ids and c.line_id not in open_ids:
                return f"choice references unknown line_id={c.line_id}"
        for s in out.inventory_syncs:
            if s.line_id not in draft_ids and s.line_id not in open_ids:
                return f"inventory_sync references unknown line_id={s.line_id}"
    if out.intent == "edit":
        if not out.edits:
            return "intent='edit' requires edits"
        for e in out.edits:
            if e.line_id not in draft_ids:
                return f"edit references unknown line_id={e.line_id}"
    if out.intent == "manage" and not (out.manage_request and out.manage_request.strip()):
        return "intent='manage' requires manage_request"
    return None


class BillingGraphService:
    """LangGraph-powered voice billing engine backed by SQLite checkpointer."""

    def __init__(
        self,
        *,
        repo: KiranaRepository,
        llm: LLMClient,
        resolver: ItemResolver,
        checkpoint_conn: sqlite3.Connection | None = None,
        manage_runner: ManageRunner | None = None,
    ) -> None:
        self._repo = repo
        self._llm = llm
        self._resolver = resolver
        self._resolver.attach_repo(repo)
        self._manage_runner = manage_runner
        self._audio_lock = threading.Lock()
        self._ephemeral_audio: dict[str, bytes] = {}
        if checkpoint_conn is None:
            checkpoint_conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._checkpointer = SqliteSaver(checkpoint_conn)
        self._checkpointer.setup()
        self._graph = self._build_graph()

    def set_manage_runner(self, runner: ManageRunner) -> None:
        self._manage_runner = runner

    def _build_graph(self):
        builder = StateGraph(BillingState)
        builder.add_node("classify", self._node_classify)
        builder.add_node("add_items", self._node_add_items)
        builder.add_node("resolve", self._node_resolve)
        builder.add_node("apply_answers", self._node_apply_answers)
        builder.add_node("apply_edits", self._node_apply_edits)
        builder.add_node("commit", self._node_commit)
        builder.add_node("cancel", self._node_cancel)
        builder.add_node("bill_pay", self._node_bill_pay)
        builder.add_node("add_to_credit", self._node_add_to_credit)
        builder.add_node("manage_agent", self._node_manage_agent)
        builder.add_node("clarify", self._node_clarify)
        builder.add_node("ask", self._node_ask)
        builder.add_node("present", self._node_present)

        builder.add_edge(START, "classify")
        builder.add_conditional_edges(
            "classify",
            self._route_after_classify,
            {
                "new_bill": "add_items",
                "answer": "apply_answers",
                "edit": "apply_edits",
                "confirm": "commit",
                "cancel": "cancel",
                "bill_pay": "bill_pay",
                "add_to_credit": "add_to_credit",
                "manage": "manage_agent",
                "unclear": "clarify",
                "confirm_blocked": "ask",
            },
        )
        builder.add_edge("add_items", "resolve")

        for mut_node in ("resolve", "apply_answers", "apply_edits"):
            builder.add_conditional_edges(
                mut_node,
                self._route_after_mutation,
                {"ask": "ask", "present": "present"},
            )

        for end_node in (
            "ask",
            "present",
            "commit",
            "cancel",
            "bill_pay",
            "add_to_credit",
            "manage_agent",
            "clarify",
        ):
            builder.add_edge(end_node, END)

        return builder.compile(checkpointer=self._checkpointer)

    # ------------------------------------------------------------------
    # Public Turn Entrypoint
    # ------------------------------------------------------------------
    def run_turn(
        self,
        *,
        shop_id: int,
        user_id: int,
        shop_code: str,
        session_id: str,
        mode: str = "new_bill",
        text: str | None = None,
        audio_bytes: bytes | None = None,
        audio_format: str = "wav",
        ui_action: str | None = None,
        ui_choices: list[dict[str, Any]] | None = None,
        ui_credit: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        thread_id = f"{shop_code}:{mode}:{session_id}"
        config = {"configurable": {"thread_id": thread_id}}
        shop = self._repo.get_shop(shop_id)

        audio_ref: str | None = None
        if audio_bytes is not None:
            audio_ref = uuid.uuid4().hex
            with self._audio_lock:
                self._ephemeral_audio[audio_ref] = audio_bytes

        inp: BillingState = {
            "shop_id": shop_id,
            "user_id": user_id,
            "shop_code": shop_code,
            "thread_id": thread_id,
            "mode": "manage" if mode == "manage" else "new_bill",
            "ui_action": ui_action,  # type: ignore[typeddict-item]
            "ui_choices": ui_choices,
            "ui_credit": ui_credit,
            "input_text": text,
            "input_audio_ref": audio_ref,
            "input_audio_format": audio_format,
            "committed_transaction": None,
            "credit_customer": None,
            "learned_aliases": [],
            "manage_response": None,
        }
        # Seed default shop language only if state doesn't already have one
        existing = self._graph.get_state(config)
        if not existing.values or not existing.values.get("language"):
            inp["language"] = shop.language

        try:
            result = self._graph.invoke(inp, config=config)
        finally:
            if audio_ref is not None:
                with self._audio_lock:
                    self._ephemeral_audio.pop(audio_ref, None)
        return {
            "thread_id": thread_id,
            "phase": result.get("phase", "idle"),
            "language": result.get("language", shop.language),
            "transcript": result.get("last_transcript", ""),
            "reply": result.get("reply_text", ""),
            "draft_lines": result.get("draft_lines", []),
            "open_questions": result.get("open_questions", []),
            "total_amount": result.get("total_amount", 0.0),
            "committed_transaction": result.get("committed_transaction"),
            "credit_customer": result.get("credit_customer"),
            "learned_aliases": result.get("learned_aliases", []),
            "manage_response": result.get("manage_response"),
        }

    def get_session_state(self, *, shop_code: str, mode: str, session_id: str) -> dict[str, Any]:
        thread_id = f"{shop_code}:{mode}:{session_id}"
        snap = self._graph.get_state({"configurable": {"thread_id": thread_id}})
        vals = snap.values or {}
        return {
            "thread_id": thread_id,
            "phase": vals.get("phase", "idle"),
            "language": vals.get("language", "hi"),
            "draft_lines": vals.get("draft_lines", []),
            "open_questions": vals.get("open_questions", []),
            "total_amount": vals.get("total_amount", 0.0),
        }

    # ------------------------------------------------------------------
    # Graph Nodes
    # ------------------------------------------------------------------
    def _node_classify(self, state: BillingState) -> dict[str, Any]:
        shop_id = state["shop_id"]
        shop = self._repo.get_shop(shop_id)
        cur_lang = state.get("language") or shop.language
        ui_action = state.get("ui_action")

        # UI Confirm / Cancel / Bill Pay buttons bypass the LLM completely
        if ui_action in ("confirm", "cancel", "bill_pay"):
            classified = ClassifyOutput(intent=ui_action, transcript="", language=cur_lang)
            return {
                "classified": classified.model_dump(),
                "last_transcript": "",
                "input_audio_ref": None,
                "ui_action": None,
                "ui_choices": None,
                "ui_credit": None,
            }

        # Structured UI customer credit assignment bypasses LLM
        ui_credit = state.get("ui_credit")
        if ui_credit:
            classified = ClassifyOutput(
                intent="add_to_credit",
                transcript="",
                language=cur_lang,
                customer_id=ui_credit.get("customer_id"),
                customer_name=ui_credit.get("customer_name"),
            )
            return {
                "classified": classified.model_dump(),
                "last_transcript": "",
                "input_audio_ref": None,
                "ui_action": None,
                "ui_choices": None,
                "ui_credit": None,
            }

        # Structured UI multi-item choices bypass LLM text parsing & validate directly
        ui_choices = state.get("ui_choices")
        if ui_choices:
            from app.schemas import ClassifiedChoice

            parsed_choices = [ClassifiedChoice.model_validate(c) for c in ui_choices]
            candidate_out = ClassifyOutput(
                intent="answer",
                transcript="",
                language=cur_lang,
                choices=parsed_choices,
            )
            err = _validate_classify_output(candidate_out, state)
            if err is not None:
                candidate_out = ClassifyOutput(intent="unclear", transcript="", language=cur_lang)
            return {
                "classified": candidate_out.model_dump(),
                "last_transcript": "",
                "input_audio_ref": None,
                "ui_action": None,
                "ui_choices": None,
            }

        top_records = self._repo.get_top_items(shop_id, limit=25)
        aliases_by_item = self._repo.list_aliases_for_items(
            shop_id, [it.id for it in top_records]
        )
        top_items = []
        for it in top_records:
            alias_strings: list[str] = []
            seen = {it.name.strip().lower()}
            for al in aliases_by_item.get(it.id, []):
                for val in (al.spoken, al.transliterated):
                    cleaned = val.strip()
                    if cleaned and cleaned.lower() not in seen:
                        seen.add(cleaned.lower())
                        alias_strings.append(cleaned)
            top_items.append(
                {
                    "id": it.id,
                    "name": it.name,
                    "category": it.category,
                    "pack_size": it.pack_size,
                    "unit": it.unit,
                    "price": it.price,
                    "aliases": alias_strings,
                }
            )
        draft_summaries = [
            DraftLineSummary(
                line_id=ln["line_id"],
                spoken=ln["spoken"],
                transliterated=ln["transliterated"],
                item_id=ln.get("item_id"),
                item_name=ln.get("item_name"),
                category=ln.get("category", "loose"),
                pack_size=ln.get("pack_size", ""),
                qty=ln.get("qty", 1.0),
                unit=ln.get("unit", "pcs"),
                unit_price=ln.get("unit_price"),
                status=ln.get("status", "unresolved"),
            )
            for ln in (state.get("draft_lines") or [])
        ]
        open_q_summaries = [
            OpenQuestionSummary(
                line_id=q["line_id"],
                kind=q["kind"],
                prompt=q.get("prompt", ""),
                candidates=q.get("candidates", []),
            )
            for q in (state.get("open_questions") or [])
        ]
        cur_phase = state.get("phase", "idle")
        customer_context: list[dict[str, object]] = []
        if cur_phase in ("committed", "awaiting_credit_customer"):
            customer_context = [
                {
                    "id": c.id,
                    "name": c.name,
                    "phone": c.phone,
                    "outstanding_amount": c.outstanding_amount,
                }
                for c in self._repo.list_customers(shop_id, limit=50)
            ]

        ctx = ClassifyContext(
            mode=state.get("mode", "new_bill"),
            phase=cur_phase,
            shop_language=cur_lang,
            draft_lines=draft_summaries,
            open_questions=open_q_summaries,
            top_items=top_items,
            customers=customer_context,
            committed_transaction_id=state.get("last_committed_tx_id"),
            committed_total_amount=state.get("last_committed_total"),
        )

        audio_ref = state.get("input_audio_ref")
        audio_bytes: bytes | None = None
        if audio_ref:
            with self._audio_lock:
                audio_bytes = self._ephemeral_audio.pop(audio_ref, None)
        audio_fmt = state.get("input_audio_format") or "wav"
        text = state.get("input_text")

        def _call(retry_reason: str | None = None) -> ClassifyOutput:
            try:
                return self._llm.classify(
                    ClassifyInput(
                        text=text,
                        audio_bytes=audio_bytes,
                        audio_format=audio_fmt,  # type: ignore[arg-type]
                        context=ctx,
                        retry_reason=retry_reason,
                    )
                )
            except Exception as exc:
                print(f"exception: {exc}")
                return ClassifyOutput(intent="unclear", transcript=text or "", language=cur_lang)

        out = _call()
        print("OUT",out)
        err = _validate_classify_output(out, state)
        if err is not None:
            # Retry once with validation error feedback, then downgrade to unclear
            out_retry = _call(retry_reason=err)
            if _validate_classify_output(out_retry, state) is not None:
                out = ClassifyOutput(
                    intent="unclear",
                    transcript=out_retry.transcript or out.transcript or (text or ""),
                    language=out_retry.language or out.language or cur_lang,
                )
            else:
                out = out_retry

        # Override language with spoken language if detected
        next_lang = out.language or cur_lang
        return {
            "classified": out.model_dump(),
            "last_transcript": out.transcript,
            "language": next_lang,
            "input_audio_ref": None,
            "input_text": None,
            "ui_action": None,
        }

    def _route_after_classify(self, state: BillingState) -> str:
        classified = state.get("classified") or {}
        intent = classified.get("intent", "unclear")
        if intent == "confirm":
            draft_lines = state.get("draft_lines") or []
            has_open = any(ln.get("status") != "resolved" for ln in draft_lines)
            if has_open:
                return "confirm_blocked"
            return "confirm"
        if intent in ("new_bill", "answer", "edit", "cancel", "bill_pay", "add_to_credit", "manage"):
            return intent
        return "unclear"

    def _node_add_items(self, state: BillingState) -> dict[str, Any]:
        classified = state.get("classified") or {}
        # If previous turn finished a bill or credit/payment phase, start fresh
        prev_phase = state.get("phase", "idle")
        finished_phases = (
            "committed",
            "cancelled",
            "paid",
            "credit_assigned",
            "awaiting_credit_customer",
        )
        draft_lines = (
            []
            if prev_phase in finished_phases
            else list(state.get("draft_lines") or [])
        )
        seq = 1 if prev_phase in finished_phases else int(state.get("next_line_seq") or 1)

        for raw_item in classified.get("items") or []:
            qty_parsed = parse_indian_quantity(raw_item.get("qty")) or 1.0
            unit_norm = normalise_unit(raw_item.get("unit"), default="pcs")
            pack_size = (raw_item.get("pack_size") or "").strip()
            cat = infer_item_category(raw_item.get("category"), unit_norm, pack_size)
            line_id = f"L{seq}"
            seq += 1
            draft_lines.append(
                {
                    "line_id": line_id,
                    "spoken": raw_item["spoken"],
                    "transliterated": raw_item["transliterated"],
                    "english": raw_item.get("english"),
                    "category": cat,
                    "pack_size": pack_size,
                    "qty": qty_parsed,
                    "unit": unit_norm,
                    "item_id": None,
                    "item_name": None,
                    "item_unit": None,
                    "unit_price": None,
                    "line_total": None,
                    "status": "unresolved",
                    "candidates": [],
                    "pending_inline_price": raw_item.get("inline_price"),
                    "pending_inline_basis": raw_item.get("inline_price_basis", "unclear"),
                    "asks_count": 0,
                    "is_new_item": False,
                    "is_one_off": False,
                    "pending_learn": False,
                }
            )
        return {
            "draft_lines": draft_lines,
            "next_line_seq": seq,
            "open_questions": [] if prev_phase in finished_phases else (state.get("open_questions") or []),
            "last_committed_tx_id": None if prev_phase in finished_phases else state.get("last_committed_tx_id"),
            "last_committed_total": None if prev_phase in finished_phases else state.get("last_committed_total"),
            "phase": "drafting",
        }

    def _node_resolve(self, state: BillingState) -> dict[str, Any]:
        shop_id = state["shop_id"]
        items = self._repo.list_items(shop_id, limit=500)
        aliases = self._repo.list_aliases(shop_id)
        catalog_index = self._resolver.build_catalog_index(items, aliases) if items else None
        draft_lines = [dict(ln) for ln in (state.get("draft_lines") or [])]

        for ln in draft_lines:
            if ln.get("status") == "resolved":
                continue
            res = self._resolver.resolve(
                spoken=ln["spoken"],
                transliterated=ln["transliterated"],
                english=ln.get("english"),
                items=items,
                aliases=aliases,
                pack_size=ln.get("pack_size"),
                catalog_index=catalog_index,
            )
            if res.status == "matched" and res.item is not None:
                ln["item_id"] = res.item.id
                ln["item_name"] = res.item.name
                ln["item_unit"] = res.item.unit
                ln["category"] = res.item.category
                ln["pack_size"] = res.item.pack_size
                if not validate_category_qty(ln["qty"], res.item.category):
                    ln["unit_price"] = res.item.price
                    ln["status"] = "needs_qty"
                    ln["candidates"] = []
                    continue
                inline_p = ln.get("pending_inline_price")
                inline_b = ln.get("pending_inline_basis", "unclear")
                if inline_p is not None:
                    if inline_b == "unclear" and ln["qty"] != 1.0:
                        ln["status"] = "needs_basis"
                    else:
                        basis = "per_unit" if inline_b == "unclear" else inline_b
                        up, lt, target_u = compute_line_pricing(
                            qty=ln["qty"],
                            line_unit=ln["unit"],
                            price=inline_p,
                            basis=basis,
                            item_unit=res.item.unit,
                            category=res.item.category,
                        )
                        ln["unit_price"] = up
                        ln["line_total"] = lt
                        ln["item_unit"] = target_u
                        ln["status"] = "resolved"
                else:
                    ln["unit_price"] = res.item.price
                    ln["line_total"] = recompute_line_total_from_catalog(
                        qty=ln["qty"],
                        line_unit=ln["unit"],
                        unit_price=res.item.price,
                        item_unit=res.item.unit,
                        category=res.item.category,
                    )
                    ln["status"] = "resolved"
                ln["candidates"] = []
            elif res.status == "needs_choice":
                ln["status"] = "needs_choice"
                ln["candidates"] = [
                    {
                        "id": c.item_id,
                        "name": c.item_name,
                        "pack_size": c.pack_size,
                        "unit": c.unit,
                        "price": c.price,
                        "score": c.score,
                    }
                    for c in res.candidates
                ]
            else:
                # No candidates -> new item needing rate (unless inline price already answers it!)
                ln["is_new_item"] = True
                cat = ln.get("category", "loose")
                if not validate_category_qty(ln["qty"], cat):
                    ln["status"] = "needs_qty"
                    continue
                inline_p = ln.get("pending_inline_price")
                inline_b = ln.get("pending_inline_basis", "unclear")
                if inline_p is not None:
                    if inline_b == "unclear" and ln["qty"] != 1.0:
                        ln["status"] = "needs_basis"
                    else:
                        basis = "per_unit" if inline_b == "unclear" else inline_b
                        up, lt, target_u = compute_line_pricing(
                            qty=ln["qty"],
                            line_unit=ln["unit"],
                            price=inline_p,
                            basis=basis,
                            category=cat,
                        )
                        ln["item_name"] = _build_new_item_name(ln)
                        ln["item_unit"] = target_u
                        ln["unit_price"] = up
                        ln["line_total"] = lt
                        ln["status"] = "resolved"
                else:
                    ln["status"] = "needs_price"

        return {
            "draft_lines": draft_lines,
            "total_amount": compute_draft_total(draft_lines),
        }

    def _node_apply_answers(self, state: BillingState) -> dict[str, Any]:
        shop_id = state["shop_id"]
        classified = state.get("classified") or {}
        draft_lines = [dict(ln) for ln in (state.get("draft_lines") or [])]
        line_by_id = {ln["line_id"]: ln for ln in draft_lines}

        # Apply disambiguation choices first
        for choice in classified.get("choices") or []:
            ln = line_by_id.get(choice["line_id"])
            if not ln:
                continue
            item_id = choice.get("item_id")
            if item_id is None:
                # User said it's a new item -> ask rate (unless inline price was given)
                ln["is_new_item"] = True
                ln["candidates"] = []
                if ln.get("pending_inline_price") is not None:
                    ln["status"] = (
                        "needs_basis"
                        if ln.get("pending_inline_basis") == "unclear" and ln["qty"] != 1.0
                        else "resolved"
                    )
                    if ln["status"] == "resolved":
                        up, lt, tu = compute_line_pricing(
                            qty=ln["qty"],
                            line_unit=ln["unit"],
                            price=ln["pending_inline_price"],
                            basis=(
                                "per_unit"
                                if ln.get("pending_inline_basis") == "unclear"
                                else ln["pending_inline_basis"]
                            ),
                            category=ln.get("category", "loose"),
                        )
                        ln["item_name"] = _build_new_item_name(ln)
                        ln["item_unit"] = tu
                        ln["unit_price"] = up
                        ln["line_total"] = lt
                else:
                    ln["status"] = "needs_price"
            else:
                item = self._repo.get_item(shop_id, int(item_id))
                ln["item_id"] = item.id
                ln["item_name"] = item.name
                ln["item_unit"] = item.unit
                ln["category"] = item.category
                ln["pack_size"] = item.pack_size
                ln["is_new_item"] = False
                ln["pending_learn"] = True
                ln["candidates"] = []
                ln["unit_price"] = item.price
                if not validate_category_qty(ln["qty"], item.category):
                    ln["status"] = "needs_qty"
                    continue
                ln["line_total"] = recompute_line_total_from_catalog(
                    qty=ln["qty"],
                    line_unit=ln["unit"],
                    unit_price=item.price,
                    item_unit=item.unit,
                    category=item.category,
                )
                ln["status"] = "resolved"

        # Apply price answers
        for ans in classified.get("answers") or []:
            ln = line_by_id.get(ans["line_id"])
            if not ln:
                continue
            price = float(ans["price"])
            basis = ans.get("basis", "unclear")
            if ln.get("fallback_offered"):
                # Max asks reached (confirm_fallback already offered) -> treat supplied price as one-off price
                ln["is_one_off"] = True
                ln["is_new_item"] = False
            elif ln.get("item_id") is None:
                # Answering with a price directly for an unmatched/choice line marks it as a new item to save
                ln["is_new_item"] = True
                ln["candidates"] = []
            if basis == "unclear" and ln["qty"] != 1.0 and ln.get("status") != "needs_basis":
                # Keep price and ask whether per_unit or total
                ln["pending_inline_price"] = price
                ln["pending_inline_basis"] = "unclear"
                ln["status"] = "needs_basis"
                continue
            if basis == "unclear":
                basis = "per_unit"

            up, lt, target_u = compute_line_pricing(
                qty=ln["qty"],
                line_unit=ln["unit"],
                price=price,
                basis=basis,
                item_unit=ln.get("item_unit"),
                category=ln.get("category", "loose"),
            )
            if not ln.get("item_name"):
                ln["item_name"] = _build_new_item_name(ln)
            ln["item_unit"] = target_u
            ln["unit_price"] = up
            ln["line_total"] = lt
            ln["pending_inline_price"] = None
            ln["status"] = "resolved"

        # Apply inventory price-sync confirmations
        for sync in classified.get("inventory_syncs") or []:
            ln = line_by_id.get(sync["line_id"])
            if not ln:
                continue
            pending = ln.get("pending_price_edit")
            if not pending:
                continue
            new_up = float(pending["unit_price"])
            if sync.get("update_inventory") and ln.get("item_id") is not None:
                self._repo.update_item(
                    shop_id,
                    int(ln["item_id"]),
                    price=new_up,
                    changed_by=state.get("user_id"),
                    source="bill_edit",
                )
            ln["unit_price"] = new_up
            ln["line_total"] = float(pending["line_total"])
            ln["item_unit"] = pending["item_unit"]
            ln["pending_price_edit"] = None
            ln["status"] = "resolved"

        return {
            "draft_lines": draft_lines,
            "total_amount": compute_draft_total(draft_lines),
        }

    def _node_apply_edits(self, state: BillingState) -> dict[str, Any]:
        classified = state.get("classified") or {}
        draft_lines = [dict(ln) for ln in (state.get("draft_lines") or [])]
        to_remove: set[str] = set()

        for edit in classified.get("edits") or []:
            lid = edit["line_id"]
            op = edit["op"]
            val = edit.get("value")
            if op == "remove":
                to_remove.add(lid)
                continue
            for ln in draft_lines:
                if ln["line_id"] != lid:
                    continue
                if op == "set_qty" and val is not None:
                    ln["qty"] = float(val)
                    cat = ln.get("category", "loose")
                    if not validate_category_qty(ln["qty"], cat):
                        ln["status"] = "needs_qty"
                        continue
                    if ln.get("unit_price") is not None:
                        ln["line_total"] = recompute_line_total_from_catalog(
                            qty=ln["qty"],
                            line_unit=ln["unit"],
                            unit_price=ln["unit_price"],
                            item_unit=ln.get("item_unit") or ln["unit"],
                            category=cat,
                        )
                        if ln.get("status") == "needs_qty":
                            ln["status"] = "resolved"
                    elif ln.get("status") == "needs_qty":
                        if ln.get("pending_inline_price") is not None:
                            ln["status"] = (
                                "needs_basis"
                                if ln.get("pending_inline_basis") == "unclear" and ln["qty"] != 1.0
                                else "resolved"
                            )
                        else:
                            ln["status"] = "needs_price"
                    if ln.get("pending_price_edit"):
                        pend = dict(ln["pending_price_edit"])
                        pend["line_total"] = recompute_line_total_from_catalog(
                            qty=ln["qty"],
                            line_unit=ln["unit"],
                            unit_price=float(pend["unit_price"]),
                            item_unit=pend.get("item_unit") or ln["unit"],
                            category=cat,
                        )
                        ln["pending_price_edit"] = pend
                elif op == "set_price" and val is not None:
                    up, lt, tu = compute_line_pricing(
                        qty=ln["qty"],
                        line_unit=ln["unit"],
                        price=float(val),
                        basis="per_unit",
                        item_unit=ln.get("item_unit"),
                        category=ln.get("category", "loose"),
                    )
                    if ln.get("item_id") is not None and not ln.get("is_one_off") and up != float(ln.get("unit_price") or 0):
                        # Existing catalog item: check with user whether to update inventory too before finalizing
                        ln["pending_price_edit"] = {
                            "unit_price": up,
                            "line_total": lt,
                            "item_unit": tu,
                        }
                        ln["status"] = "needs_inventory_confirm"
                    else:
                        ln["unit_price"] = up
                        ln["line_total"] = lt
                        ln["item_unit"] = tu
                        if not ln.get("item_name"):
                            ln["item_name"] = _build_new_item_name(ln)
                        ln["status"] = "resolved"

        draft_lines = [ln for ln in draft_lines if ln["line_id"] not in to_remove]
        return {
            "draft_lines": draft_lines,
            "total_amount": compute_draft_total(draft_lines),
        }

    def _route_after_mutation(self, state: BillingState) -> str:
        draft_lines = state.get("draft_lines") or []
        if any(ln.get("status") != "resolved" for ln in draft_lines):
            return "ask"
        return "present"

    def _node_ask(self, state: BillingState) -> dict[str, Any]:
        lang = state.get("language") or "hi"
        draft_lines = [dict(ln) for ln in (state.get("draft_lines") or [])]
        specs: list[QuestionPromptSpec] = []
        open_qs: list[dict[str, Any]] = []

        classified = state.get("classified") or {}
        if classified.get("intent") == "confirm":
            # Confirm blocked because unresolved lines exist
            blocked_msg = format_confirm_blocked_message(lang)
            return {
                "phase": "awaiting_answer",
                "reply_text": blocked_msg,
            }

        for ln in draft_lines:
            status = ln.get("status")
            if status == "resolved":
                continue
            asks = int(ln.get("asks_count") or 0)
            pending_edit = ln.get("pending_price_edit") or {}
            if status == "needs_inventory_confirm":
                kind = "inventory_price_sync"
                inline_price = pending_edit.get("unit_price")
                q_spoken = ln.get("item_name") or ln["spoken"]
                q_unit = ln.get("item_unit") or ln["unit"]
            elif status == "needs_qty":
                kind = "whole_qty"
                inline_price = ln.get("pending_inline_price")
                q_spoken = ln.get("item_name") or ln["spoken"]
                q_unit = ln.get("item_unit") or ln["unit"]
            elif asks >= 2:
                kind = "confirm_fallback"
                ln["fallback_offered"] = True
                inline_price = ln.get("pending_inline_price")
                q_spoken = ln["spoken"]
                q_unit = ln["unit"]
            elif status == "needs_choice":
                kind = "choice"
                inline_price = ln.get("pending_inline_price")
                q_spoken = ln["spoken"]
                q_unit = ln["unit"]
            elif status == "needs_basis":
                kind = "basis"
                inline_price = ln.get("pending_inline_price")
                q_spoken = ln["spoken"]
                q_unit = ln["unit"]
            else:
                kind = "price"
                inline_price = ln.get("pending_inline_price")
                q_spoken = ln["spoken"]
                q_unit = ln["unit"]

            ln["asks_count"] = asks + 1
            spec = QuestionPromptSpec(
                line_id=ln["line_id"],
                kind=kind,  # type: ignore[arg-type]
                spoken=q_spoken,
                category=ln.get("category", "loose"),
                qty=ln["qty"],
                unit=q_unit,
                candidates=ln.get("candidates", []),
                inline_price=inline_price,
            )
            specs.append(spec)
            open_qs.append(
                {
                    "line_id": ln["line_id"],
                    "kind": kind,
                    "spoken": q_spoken,
                    "qty": ln["qty"],
                    "unit": q_unit,
                    "candidates": ln.get("candidates", []),
                    "inline_price": inline_price,
                }
            )

        choice_specs = [s for s in specs if s.kind == "choice"]
        other_specs = [s for s in specs if s.kind != "choice"]
        reply_parts: list[str] = []
        if choice_specs:
            reply_parts.append(format_choice_summary([s.spoken for s in choice_specs], lang))
        if other_specs:
            reply_parts.append(self._llm.phrase_questions(other_specs, lang))
        batched_text = " ".join(p for p in reply_parts if p).strip()
        for q in open_qs:
            q["prompt"] = batched_text

        return {
            "draft_lines": draft_lines,
            "open_questions": open_qs,
            "phase": "awaiting_answer",
            "reply_text": batched_text,
            "total_amount": compute_draft_total(draft_lines),
        }

    def _node_present(self, state: BillingState) -> dict[str, Any]:
        lang = state.get("language") or "hi"
        draft_lines = state.get("draft_lines") or []
        total = compute_draft_total(draft_lines)
        reply = format_bill_presentation(draft_lines, total, lang)
        return {
            "open_questions": [],
            "phase": "ready" if draft_lines else "idle",
            "total_amount": total,
            "reply_text": reply,
        }

    def _node_commit(self, state: BillingState) -> dict[str, Any]:
        shop_id = state["shop_id"]
        user_id = state["user_id"]
        lang = state.get("language") or "hi"
        draft_lines = state.get("draft_lines") or []

        if not draft_lines:
            return {
                "phase": "idle",
                "reply_text": format_empty_confirm_message(lang),
            }

        commit_lines: list[CommitLineInput] = []
        new_items: list[NewItemSeedInput] = []
        aliases_to_learn: list[AliasLearnInput] = []

        for ln in draft_lines:
            is_one_off = bool(ln.get("is_one_off"))
            is_new = (not is_one_off) and (ln.get("item_id") is None)
            item_name = ln.get("item_name") or _build_new_item_name(ln)
            unit_for_item = ln.get("item_unit") or ln["unit"]
            latin_trans = ensure_latin_transliteration(ln["transliterated"] or ln["spoken"])
            folded = normalise_text(latin_trans or ln["spoken"])

            if is_new:
                new_items.append(
                    NewItemSeedInput(
                        line_id=ln["line_id"],
                        name=item_name,
                        category=ln.get("category", "loose"),
                        pack_size=ln.get("pack_size", ""),
                        unit=unit_for_item,
                        price=float(ln["unit_price"]),
                        spoken=ln["spoken"],
                        transliterated=latin_trans,
                        folded=folded if not is_partial_word(latin_trans or ln["spoken"]) else "",
                        lang=lang,
                        source="learned",
                    )
                )
            elif ln.get("pending_learn") and ln.get("item_id") is not None and not is_one_off:
                if folded and len(folded) >= 2 and not is_partial_word(latin_trans or ln["spoken"]):
                    aliases_to_learn.append(
                        AliasLearnInput(
                            item_id=int(ln["item_id"]),
                            spoken=ln["spoken"],
                            transliterated=latin_trans,
                            folded=folded,
                            lang=lang,
                            source="learned",
                        )
                    )

            # Use effective qty in item's unit when unit was converted (e.g. 250g -> 0.25kg or 6 pcs -> 0.5 dozen)
            line_qty = float(ln["qty"])
            cat = ln.get("category", "loose")
            if ln.get("unit") != unit_for_item and cat in ("loose", "counted"):
                from app.nlp.quantities import convert_quantity

                conv = convert_quantity(line_qty, ln["unit"], unit_for_item)
                if conv is not None:
                    line_qty = conv

            commit_lines.append(
                CommitLineInput(
                    line_id=ln["line_id"],
                    item_id=ln.get("item_id"),
                    item_name=item_name,
                    spoken=ln["spoken"],
                    category=cat,
                    qty=line_qty,
                    unit=unit_for_item,
                    unit_price=float(ln["unit_price"]),
                    is_one_off=is_one_off,
                )
            )

        # Resolve newly created item_ids in commit_lines cleanly inside repo.commit_bill?
        # Let's first run commit_bill: wait - commit_lines for new items currently have item_id=None!
        # Let's link created item_ids back cleanly in repo or pass line_id -> handled below!
        res = self._repo.commit_bill(
            shop_id,
            user_id=user_id,
            thread_id=state.get("thread_id", ""),
            lines=commit_lines,
            new_items=new_items,
            aliases_to_learn=aliases_to_learn,
        )
        if res.created_items or res.learned_aliases:
            self._resolver.warm_records(
                items=res.created_items, aliases=res.learned_aliases
            )
        shop = self._repo.get_shop(shop_id)
        reply = format_committed_message(
            res.transaction.id, res.transaction.total_amount, shop.upi_id, lang
        )
        return {
            "phase": "committed",
            "draft_lines": [],
            "open_questions": [],
            "next_line_seq": 1,
            "total_amount": 0.0,
            "reply_text": reply,
            "committed_transaction": res.transaction.model_dump(),
            "last_committed_tx_id": res.transaction.id,
            "last_committed_total": res.transaction.total_amount,
            "learned_aliases": [a.model_dump() for a in res.learned_aliases],
        }

    def _node_bill_pay(self, state: BillingState) -> dict[str, Any]:
        shop_id = state["shop_id"]
        lang = state.get("language") or "hi"
        tx_id = state.get("last_committed_tx_id")
        tx_dict: dict[str, Any] | None = None
        if tx_id is not None:
            try:
                tx = self._repo.mark_transaction_paid(shop_id, transaction_id=int(tx_id))
                tx_dict = tx.model_dump()
            except Exception:
                tx_dict = None
        return {
            "phase": "paid",
            "draft_lines": [],
            "open_questions": [],
            "next_line_seq": 1,
            "total_amount": 0.0,
            "last_committed_tx_id": None,
            "last_committed_total": None,
            "committed_transaction": tx_dict,
            "reply_text": format_bill_paid_message(tx_id, lang),
        }

    def _node_add_to_credit(self, state: BillingState) -> dict[str, Any]:
        shop_id = state["shop_id"]
        user_id = state["user_id"]
        lang = state.get("language") or "hi"
        tx_id = state.get("last_committed_tx_id")
        if tx_id is None:
            return {
                "reply_text": format_no_bill_for_credit_message(lang),
            }

        classified = state.get("classified") or {}
        customer_id = classified.get("customer_id")
        raw_name = classified.get("customer_name") or ""
        clean_name = _clean_customer_name(raw_name)
        create_new = bool(classified.get("create_new_customer"))

        open_qs = state.get("open_questions") or []
        prev_spoken_name = ""
        for q in open_qs:
            if q.get("kind") == "credit_customer":
                prev_spoken_name = str(q.get("spoken") or "").strip()
                break

        target_customer_id: int | None = int(customer_id) if customer_id is not None else None
        created_new = False

        if target_customer_id is None:
            if create_new:
                new_name = clean_name or prev_spoken_name
                if new_name:
                    exact, _ = self._repo.find_customer_candidates(shop_id, new_name)
                    if exact is not None:
                        target_customer_id = exact.id
                    else:
                        created_cust = self._repo.create_customer(
                            shop_id, name=new_name.title(), user_id=user_id
                        )
                        target_customer_id = created_cust.id
                        created_new = True
            elif clean_name:
                exact, candidates = self._repo.find_customer_candidates(shop_id, clean_name)
                if exact is not None:
                    target_customer_id = exact.id
                elif candidates:
                    tx_total = float(state.get("last_committed_total") or 0.0)
                    cand_dicts = [
                        {
                            "id": c.id,
                            "name": c.name,
                            "customer_code": c.customer_code,
                            "phone": c.phone,
                            "purchase_count": c.purchase_count,
                            "outstanding_amount": c.outstanding_amount,
                        }
                        for c in candidates
                    ]
                    prompt = format_ask_credit_customer_message(
                        int(tx_id), tx_total, clean_name, cand_dicts, lang
                    )
                    return {
                        "phase": "awaiting_credit_customer",
                        "open_questions": [
                            {
                                "line_id": "CREDIT",
                                "kind": "credit_customer",
                                "spoken": clean_name,
                                "qty": 1.0,
                                "unit": "bill",
                                "candidates": cand_dicts,
                                "prompt": prompt,
                            }
                        ],
                        "reply_text": prompt,
                    }
                else:
                    created_cust = self._repo.create_customer(
                        shop_id, name=clean_name.title(), user_id=user_id
                    )
                    target_customer_id = created_cust.id
                    created_new = True

        if target_customer_id is None:
            tx_total = float(state.get("last_committed_total") or 0.0)
            all_custs = self._repo.list_customers(shop_id, limit=20)
            cand_dicts = [
                {
                    "id": c.id,
                    "name": c.name,
                    "customer_code": c.customer_code,
                    "phone": c.phone,
                    "purchase_count": c.purchase_count,
                    "outstanding_amount": c.outstanding_amount,
                }
                for c in all_custs
            ]
            prompt = format_ask_credit_customer_message(
                int(tx_id), tx_total, "", cand_dicts, lang
            )
            return {
                "phase": "awaiting_credit_customer",
                "open_questions": [
                    {
                        "line_id": "CREDIT",
                        "kind": "credit_customer",
                        "spoken": "",
                        "qty": 1.0,
                        "unit": "bill",
                        "candidates": cand_dicts,
                        "prompt": prompt,
                    }
                ],
                "reply_text": prompt,
            }

        tx, cust = self._repo.assign_transaction_credit(
            shop_id,
            transaction_id=int(tx_id),
            customer_id=target_customer_id,
            user_id=user_id,
        )
        reply = format_credit_assigned_message(
            tx.id,
            tx.total_amount,
            cust.name,
            cust.outstanding_amount,
            created_new,
            lang,
        )
        return {
            "phase": "credit_assigned",
            "open_questions": [],
            "last_committed_tx_id": None,
            "last_committed_total": None,
            "committed_transaction": tx.model_dump(),
            "credit_customer": cust.model_dump(),
            "reply_text": reply,
        }

    def _node_cancel(self, state: BillingState) -> dict[str, Any]:
        lang = state.get("language") or "hi"
        if state.get("phase") == "awaiting_credit_customer" and state.get("last_committed_tx_id"):
            tx = self._repo.get_transaction(
                state["shop_id"], int(state["last_committed_tx_id"])
            )
            return {
                "phase": "committed",
                "open_questions": [],
                "committed_transaction": tx.model_dump(),
                "reply_text": format_credit_cancelled_message(lang),
            }
        return {
            "phase": "cancelled",
            "draft_lines": [],
            "open_questions": [],
            "next_line_seq": 1,
            "total_amount": 0.0,
            "last_committed_tx_id": None,
            "last_committed_total": None,
            "reply_text": format_cancelled_message(lang),
        }

    def _node_manage_agent(self, state: BillingState) -> dict[str, Any]:
        classified = state.get("classified") or {}
        req = classified.get("manage_request") or state.get("last_transcript") or ""
        lang = state.get("language") or "hi"
        if self._manage_runner is not None:
            m_res = self._manage_runner(
                state["shop_id"], state["user_id"], req, lang
            )
            return {
                "manage_response": m_res,
                "reply_text": str(m_res.get("reply", "")),
            }
        return {
            "manage_response": {"reply": "Manage agent not configured", "pending_confirmation": None},
            "reply_text": "Manage agent not configured",
        }

    def _node_clarify(self, state: BillingState) -> dict[str, Any]:
        lang = state.get("language") or "hi"
        return {"reply_text": format_unclear_message(lang)}
