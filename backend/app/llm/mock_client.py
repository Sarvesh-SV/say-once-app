from __future__ import annotations

import re
from collections import deque
from typing import Callable

from app.llm.base import LLMClient
from app.schemas import (
    ClassifiedAnswer,
    ClassifiedChoice,
    ClassifiedEdit,
    ClassifiedInventorySync,
    ClassifiedItem,
    ClassifyInput,
    ClassifyOutput,
    QuestionPromptSpec,
)

# Indian fraction & number words (used by offline MockLLM parser)
_FRACTION_WORDS = {
    "aadha": 0.5,
    "adha": 0.5,
    "half": 0.5,
    "paav": 0.25,
    "pav": 0.25,
    "quarter": 0.25,
    "dedh": 1.5,
    "dhai": 2.5,
    "sawa": 1.25,
    "paune": 0.75,
    "ek": 1.0,
    "do": 2.0,
    "teen": 3.0,
    "char": 4.0,
    "paanch": 5.0,
    "panch": 5.0,
}

_UNIT_ALIASES = {
    "kg": "kg",
    "kilo": "kg",
    "kilogram": "kg",
    "g": "g",
    "gm": "g",
    "gms": "g",
    "gram": "g",
    "grams": "g",
    "l": "l",
    "ltr": "l",
    "litre": "l",
    "liter": "l",
    "ml": "ml",
    "pcs": "pcs",
    "pc": "pcs",
    "piece": "pcs",
    "pieces": "pcs",
    "pkt": "pack",
    "pack": "pack",
    "packet": "pack",
    "dozen": "dozen",
    "darjan": "dozen",
}

_DEVANAGARI_HINT_RE = re.compile(r"[\u0900-\u097F]")


def _detect_lang(text: str, default: str = "hi") -> str:
    if _DEVANAGARI_HINT_RE.search(text):
        return "hi"
    lowered = text.lower()
    hindi_markers = ("rupay", "rupee", "kilo", "aadha", "paav", "dedh", "dhai", "aur", "chahiye", "daal", "dal", "cheeni", "atta")
    if any(m in lowered for m in hindi_markers):
        return "hi"
    return default or "en"


def _parse_qty_unit_phrase(segment: str) -> tuple[float | None, str | None, str]:
    tokens = segment.strip().split()
    qty: float | None = None
    unit: str | None = None
    consumed = 0

    if tokens:
        t0 = tokens[0].lower()
        if re.fullmatch(r"\d+(?:\.\d+)?", t0):
            qty = float(t0)
            consumed = 1
        elif t0 in _FRACTION_WORDS:
            qty = _FRACTION_WORDS[t0]
            consumed = 1

    if consumed == 1 and len(tokens) > 1:
        t1 = tokens[1].lower().rstrip(".")
        if t1 in _UNIT_ALIASES:
            unit = _UNIT_ALIASES[t1]
            consumed = 2

    # Handle inline unit attached to digits e.g. "250g", "1kg"
    if consumed == 0 and tokens:
        m = re.fullmatch(r"(\d+(?:\.\d+)?)([a-zA-Z]+)", tokens[0])
        if m and m.group(2).lower() in _UNIT_ALIASES:
            qty = float(m.group(1))
            unit = _UNIT_ALIASES[m.group(2).lower()]
            consumed = 1

    remaining = " ".join(tokens[consumed:]).strip()
    return qty, unit, remaining


class MockLLMClient(LLMClient):
    """Deterministic mock LLM for unit/graph tests and API-key-free local demos."""

    def __init__(
        self,
        scripted: list[ClassifyOutput | Callable[[ClassifyInput], ClassifyOutput]] | None = None,
    ) -> None:
        self._scripted: deque[ClassifyOutput | Callable[[ClassifyInput], ClassifyOutput]] = deque(
            scripted or []
        )
        self.classify_calls: list[ClassifyInput] = []
        self.phrase_calls: list[tuple[list[QuestionPromptSpec], str]] = []

    def push_response(
        self, response: ClassifyOutput | Callable[[ClassifyInput], ClassifyOutput]
    ) -> None:
        self._scripted.append(response)

    def classify(self, inp: ClassifyInput) -> ClassifyOutput:
        self.classify_calls.append(inp)
        if self._scripted:
            nxt = self._scripted.popleft()
            return nxt(inp) if callable(nxt) else nxt

        raw = (inp.text or "").strip()
        if not raw and inp.audio_bytes is not None:
            # In offline mock mode without text, treat unreadable audio as unclear
            return ClassifyOutput(intent="unclear", transcript="", language=inp.context.shop_language)

        lowered = raw.lower()
        lang = _detect_lang(raw, inp.context.shop_language)

        if inp.context.mode == "manage":
            return ClassifyOutput(
                intent="manage",
                transcript=raw,
                language=lang,
                manage_request=raw,
            )

        # Direct confirm / cancel keywords (only when not answering an open inventory sync or credit customer question)
        has_inv_sync_q = any(q.kind == "inventory_price_sync" for q in inp.context.open_questions)
        has_credit_q = any(q.kind == "credit_customer" for q in inp.context.open_questions)

        if inp.context.phase in ("committed", "awaiting_credit_customer"):
            if lowered in (
                "bill pay",
                "bill paid",
                "paid",
                "payment done",
                "cash",
                "new bill",
                "paisa mil gaya",
                "pay",
            ):
                return ClassifyOutput(intent="bill_pay", transcript=raw, language=lang)

            if lowered in ("cancel", "nahi", "chhodo", "band karo", "abort"):
                return ClassifyOutput(intent="cancel", transcript=raw, language=lang)

            if lowered in (
                "add to credit",
                "add credit",
                "credit",
                "udhar",
                "udhaar",
                "khata",
                "add bill to credit",
                "add this bill to credit",
                "udhar mein daalo",
                "khate mein likho",
            ):
                return ClassifyOutput(
                    intent="add_to_credit",
                    transcript=raw,
                    language=lang,
                    customer_name=None,
                )

            # Explicit credit phrasing: "add this bill to Ramesh credit", "credit to Ramesh", "udhar Ramesh"
            credit_patterns = (
                r"(?:add\s+(?:this\s+)?(?:bill\s+)?to\s+)(.+?)(?:'s)?\s+(?:credit|udhar|khata|account)\b",
                r"(?:add\s+(?:this\s+)?(?:bill\s+)?to\s+)(?:credit|udhar|khata)\s+(?:of|for|to)?\s*(.+)",
                r"(?:credit|udhar|khata)\s+(?:to|for|of)\s+(.+)",
                r"^(.+?)(?:'s)?\s+(?:credit|udhar|khata|ke khate mein|ke khate me)$",
            )
            for pat in credit_patterns:
                m_cred = re.search(pat, raw, flags=re.IGNORECASE)
                if m_cred:
                    cname = m_cred.group(1).strip(" .,-")
                    if cname.lower() in (
                        "this bill",
                        "bill",
                        "the bill",
                        "credit",
                        "udhar",
                        "add",
                        "add to",
                        "put on",
                    ):
                        cname = ""
                    return ClassifyOutput(
                        intent="add_to_credit",
                        transcript=raw,
                        language=lang,
                        customer_name=cname or None,
                    )

            if any(k in lowered for k in ("add to credit", "add credit", "udhar", "khata")):
                return ClassifyOutput(
                    intent="add_to_credit",
                    transcript=raw,
                    language=lang,
                    customer_name=None,
                )

            if has_credit_q or inp.context.phase == "awaiting_credit_customer":
                if any(k in lowered for k in ("new customer", "create new", "naya", "new")):
                    return ClassifyOutput(
                        intent="add_to_credit",
                        transcript=raw,
                        language=lang,
                        create_new_customer=True,
                    )
                for cust in inp.context.customers:
                    cname = str(cust.get("name", "")).lower()
                    if cname and (cname == lowered or lowered == cname.split()[0]):
                        return ClassifyOutput(
                            intent="add_to_credit",
                            transcript=raw,
                            language=lang,
                            customer_id=int(cust["id"]),  # type: ignore[arg-type]
                            customer_name=str(cust.get("name", "")),
                        )
                if raw:
                    return ClassifyOutput(
                        intent="add_to_credit",
                        transcript=raw,
                        language=lang,
                        customer_name=raw,
                    )

        if not has_inv_sync_q and not has_credit_q and lowered in ("confirm", "ok", "haan", "han", "done", "finalize", "bill banao", "paka"):
            return ClassifyOutput(intent="confirm", transcript=raw, language=lang)
        if not has_inv_sync_q and not has_credit_q and lowered in ("cancel", "nahi", "chhodo", "band karo", "abort"):
            return ClassifyOutput(intent="cancel", transcript=raw, language=lang)
        if lowered in ("??", "...", "noise", "unclear"):
            return ClassifyOutput(intent="unclear", transcript=raw, language=lang)

        # Edit intents
        if lowered.startswith("remove ") or lowered.startswith("hatao "):
            target = lowered.split(" ", 1)[1].strip()
            for line in inp.context.draft_lines:
                if target in line.transliterated.lower() or target in (line.item_name or "").lower():
                    return ClassifyOutput(
                        intent="edit",
                        transcript=raw,
                        language=lang,
                        edits=[ClassifiedEdit(line_id=line.line_id, op="remove")],
                    )

        price_edit = re.search(r"(?:set|change|update)\s+(?:price|rate)\s+(?:of\s+(.+?)\s+)?to\s+(\d+(?:\.\d+)?)", lowered)
        if price_edit and inp.context.draft_lines:
            name_hint, val = price_edit.group(1), float(price_edit.group(2))
            line_id = inp.context.draft_lines[0].line_id
            if name_hint:
                for line in inp.context.draft_lines:
                    if name_hint in line.transliterated.lower() or name_hint in (line.item_name or "").lower():
                        line_id = line.line_id
                        break
            return ClassifyOutput(
                intent="edit",
                transcript=raw,
                language=lang,
                edits=[ClassifiedEdit(line_id=line_id, op="set_price", value=val)],
            )

        qty_edit = re.search(r"(?:set|change)\s+qty\s+(?:of\s+(.+?)\s+)?to\s+(\d+(?:\.\d+)?)", lowered)
        if qty_edit and inp.context.draft_lines:
            name_hint, val = qty_edit.group(1), float(qty_edit.group(2))
            line_id = inp.context.draft_lines[0].line_id
            if name_hint:
                for line in inp.context.draft_lines:
                    if name_hint in line.transliterated.lower() or name_hint in (line.item_name or "").lower():
                        line_id = line.line_id
                        break
            return ClassifyOutput(
                intent="edit",
                transcript=raw,
                language=lang,
                edits=[ClassifiedEdit(line_id=line_id, op="set_qty", value=val)],
            )

        # Open question answers / choices
        if inp.context.open_questions:
            oq = inp.context.open_questions[0]
            if oq.kind == "whole_qty":
                qty_match = re.search(r"(\d+(?:\.\d+)?)", lowered)
                if qty_match:
                    return ClassifyOutput(
                        intent="edit",
                        transcript=raw,
                        language=lang,
                        edits=[ClassifiedEdit(line_id=oq.line_id, op="set_qty", value=float(qty_match.group(1)))],
                    )
            if oq.kind == "inventory_price_sync":
                if any(k in lowered for k in ("only", "sirf", "bill only", "no", "nahi", "mat")):
                    return ClassifyOutput(
                        intent="answer",
                        transcript=raw,
                        language=lang,
                        inventory_syncs=[ClassifiedInventorySync(line_id=oq.line_id, update_inventory=False)],
                    )
                if any(k in lowered for k in ("yes", "haan", "han", "ok", "confirm", "inventory", "both", "dono", "update")):
                    return ClassifyOutput(
                        intent="answer",
                        transcript=raw,
                        language=lang,
                        inventory_syncs=[ClassifiedInventorySync(line_id=oq.line_id, update_inventory=True)],
                    )
            if oq.kind == "choice":
                if any(k in lowered for k in ("new", "naya", "alag")):
                    return ClassifyOutput(
                        intent="answer",
                        transcript=raw,
                        language=lang,
                        choices=[ClassifiedChoice(line_id=oq.line_id, item_id=None)],
                    )
                for cand in oq.candidates:
                    cname = str(cand.get("name", "")).lower()
                    cpack = str(cand.get("pack_size", "")).lower().replace(" ", "")
                    cid = int(cand["id"])  # type: ignore[arg-type]
                    low_compact = lowered.replace(" ", "")
                    if (cname and (cname in lowered or lowered in cname)) or (
                        cpack and cpack in low_compact
                    ):
                        return ClassifyOutput(
                            intent="answer",
                            transcript=raw,
                            language=lang,
                            choices=[ClassifiedChoice(line_id=oq.line_id, item_id=cid)],
                        )
            price_match = re.search(r"(\d+(?:\.\d+)?)", lowered)
            if price_match and oq.kind in ("price", "basis", "choice", "confirm_fallback"):
                basis = "unclear"
                if any(k in lowered for k in ("total", "kul", "sabka", "poora", "pura")):
                    basis = "total"
                elif any(k in lowered for k in ("per", "kilo", "kg", "rate", "bhaav", "bhav", "ek")):
                    basis = "per_unit"
                elif oq.kind in ("price", "choice"):
                    basis = "per_unit" if "total" not in lowered else "total"
                return ClassifyOutput(
                    intent="answer",
                    transcript=raw,
                    language=lang,
                    answers=[
                        ClassifiedAnswer(
                            line_id=oq.line_id,
                            price=float(price_match.group(1)),
                            basis=basis,
                        )
                    ],
                )

        # Otherwise parse items separated by comma or "aur" / "and"
        segments = [s.strip() for s in re.split(r",|\baur\b|\band\b", raw, flags=re.IGNORECASE) if s.strip()]
        items: list[ClassifiedItem] = []
        for seg in segments:
            inline_price: float | None = None
            basis = "unclear"
            m_price = re.search(r"(?:@|rs\.?|rupees?|rupay)\s*(\d+(?:\.\d+)?)|\b(\d+(?:\.\d+)?)\s*(?:rs\.?|rupees?|rupay)\b", seg, flags=re.IGNORECASE)
            cleaned_seg = seg
            if m_price:
                val_str = m_price.group(1) or m_price.group(2)
                inline_price = float(val_str)
                cleaned_seg = (seg[:m_price.start()] + " " + seg[m_price.end():]).strip()
                if "total" in seg.lower():
                    basis = "total"
                elif "per" in seg.lower() or "/kg" in seg.lower():
                    basis = "per_unit"
            qty, unit, name_part = _parse_qty_unit_phrase(cleaned_seg)
            if not name_part:
                continue
            items.append(
                ClassifiedItem(
                    spoken=name_part,
                    transliterated=name_part,
                    english=None,
                    qty=qty,
                    unit=unit,
                    inline_price=inline_price,
                    inline_price_basis=basis,
                )
            )

        if not items:
            return ClassifyOutput(intent="unclear", transcript=raw, language=lang)

        return ClassifyOutput(intent="new_bill", transcript=raw, language=lang, items=items)

    def phrase_questions(self, specs: list[QuestionPromptSpec], language: str) -> str:
        self.phrase_calls.append((specs, language))
        if not specs:
            return ""
        parts: list[str] = []
        is_hi = language.startswith("hi")
        for spec in specs:
            if spec.kind == "choice":
                cand_labels: list[str] = []
                for c in spec.candidates[:4]:
                    cname = str(c.get("name", ""))
                    cpack = str(c.get("pack_size", "")).strip()
                    if cpack and cpack.lower() not in cname.lower():
                        cand_labels.append(f"{cname} ({cpack})")
                    else:
                        cand_labels.append(cname)
                names = ", ".join(cand_labels)
                if is_hi:
                    parts.append(f"'{spec.spoken}' कौन सा है ({names}), या नया आइटम है?")
                else:
                    parts.append(f"Which '{spec.spoken}' ({names}), or is it a new item?")
            elif spec.kind == "basis":
                if is_hi:
                    parts.append(f"'{spec.spoken}' ({spec.qty:g} {spec.unit}) के {spec.inline_price:g} रुपये प्रति यूनिट हैं या कुल?")
                else:
                    parts.append(f"For '{spec.spoken}' ({spec.qty:g} {spec.unit}), is {spec.inline_price:g} per unit or total?")
            elif spec.kind == "inventory_price_sync":
                if is_hi:
                    parts.append(f"'{spec.spoken}' का नया रेट ₹{spec.inline_price:g}/{spec.unit} इन्वेंटरी में भी अपडेट करें, या सिर्फ इसी बिल के लिए?")
                else:
                    parts.append(f"Update '{spec.spoken}' price to ₹{spec.inline_price:g}/{spec.unit} in inventory too, or only for this bill?")
            elif spec.kind == "whole_qty":
                if is_hi:
                    parts.append(f"'{spec.spoken}' केवल पूरे पीस/पैक (1, 2, 3...) में बिकता है। कितनी संख्या दें?")
                else:
                    parts.append(f"'{spec.spoken}' is sold in whole units (1, 2, 3...). What whole quantity should I bill?")
            elif spec.kind == "confirm_fallback":
                if is_hi:
                    parts.append(f"'{spec.spoken}' का वन-ऑफ रेट बताएं या हटाएं?")
                else:
                    parts.append(f"Give a one-off price for '{spec.spoken}' or remove it?")
            else:
                if is_hi:
                    parts.append(f"'{spec.spoken}' ({spec.qty:g} {spec.unit}) का रेट क्या है?")
                else:
                    parts.append(f"What is the rate for '{spec.spoken}' ({spec.qty:g} {spec.unit})?")
        return " ".join(parts)
