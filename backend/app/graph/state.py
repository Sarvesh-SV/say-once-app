from __future__ import annotations

from typing import Any, Literal, TypedDict


class BillingState(TypedDict, total=False):
    # Per-turn transient inputs (audio bytes MUST be cleared in classify before checkpointing)
    shop_id: int
    user_id: int
    shop_code: str
    thread_id: str
    mode: Literal["new_bill", "manage"]
    ui_action: Literal["confirm", "cancel", "bill_pay"] | None
    ui_choices: list[dict[str, Any]] | None
    ui_credit: dict[str, Any] | None
    input_text: str | None
    input_audio_ref: str | None
    input_audio_format: str

    # Persisted session / draft state
    phase: str
    language: str
    next_line_seq: int
    draft_lines: list[dict[str, Any]]
    open_questions: list[dict[str, Any]]
    last_transcript: str
    classified: dict[str, Any] | None
    reply_text: str
    committed_transaction: dict[str, Any] | None
    last_committed_tx_id: int | None
    last_committed_total: float | None
    credit_customer: dict[str, Any] | None
    learned_aliases: list[dict[str, Any]]
    manage_response: dict[str, Any] | None
    total_amount: float
