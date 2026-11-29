from __future__ import annotations

from typing import Any


def _is_hindi(lang: str | None) -> bool:
    return (lang or "hi").lower().startswith("hi")


def format_bill_presentation(
    draft_lines: list[dict[str, Any]], total: float, language: str
) -> str:
    if not draft_lines:
        if _is_hindi(language):
            return "बिल खाली है। आइटम बोलें।"
        return "Bill is empty. Speak or type items to start."

    parts: list[str] = []
    for ln in draft_lines:
        name = ln.get("item_name") or ln.get("transliterated") or ln.get("spoken")
        qty = ln.get("qty", 1)
        unit = ln.get("unit", "pcs")
        lt = ln.get("line_total")
        if lt is not None:
            parts.append(f"{name} ({qty:g} {unit}) = Rs {float(lt):.2f}")
        else:
            parts.append(f"{name} ({qty:g} {unit})")

    summary = ", ".join(parts)
    if _is_hindi(language):
        return f"बिल तैयार है: {summary}। कुल: ₹{total:.2f}। पक्का करने के लिए Confirm दबाएं।"
    return f"Bill ready: {summary}. Total: ₹{total:.2f}. Tap Confirm to finalize."


def format_committed_message(
    tx_id: int, total: float, upi_id: str, language: str
) -> str:
    if _is_hindi(language):
        upi_note = f" UPI: {upi_id}" if upi_id else ""
        return f"बिल #{tx_id} सेव हो गया। कुल राशि: ₹{total:.2f}।{upi_note}"
    upi_note = f" UPI: {upi_id}" if upi_id else ""
    return f"Bill #{tx_id} saved. Total: ₹{total:.2f}.{upi_note}"


def format_cancelled_message(language: str) -> str:
    if _is_hindi(language):
        return "बिल रद्द कर दिया गया है।"
    return "Draft bill cancelled."


def format_unclear_message(language: str) -> str:
    if _is_hindi(language):
        return "माफ कीजिए, समझ नहीं आया। कृपया दोबारा साफ बोलें या लिखें।"
    return "Sorry, I didn't catch that. Please repeat clearly or type it."


def format_confirm_blocked_message(language: str) -> str:
    if _is_hindi(language):
        return "अभी कुछ आइटम का रेट या चयन बाकी है, पहले उसे पूरा करें।"
    return "Some items still need a rate or selection before confirming."


def format_empty_confirm_message(language: str) -> str:
    if _is_hindi(language):
        return "बिल में कोई आइटम नहीं है।"
    return "Cannot confirm an empty bill."


def format_choice_summary(spoken_items: list[str], language: str) -> str:
    joined = ", ".join(spoken_items)
    if _is_hindi(language):
        return f"कृपया इन आइटम के लिए सही विकल्प चुनें: {joined}।"
    return f"Please select matching items for: {joined}."


def format_bill_paid_message(tx_id: int | None, language: str) -> str:
    if _is_hindi(language):
        if tx_id is not None:
            return f"बिल #{tx_id} भुगतान (Paid) के रूप में दर्ज हो गया। नया बिल शुरू करने के लिए तैयार।"
        return "भुगतान दर्ज हो गया। नया बिल शुरू करने के लिए तैयार।"
    if tx_id is not None:
        return f"Bill #{tx_id} marked as paid. Ready for the next bill."
    return "Bill marked as paid. Ready for the next bill."


def format_ask_credit_customer_message(
    tx_id: int,
    total: float,
    spoken_name: str,
    candidates: list[dict[str, Any]],
    language: str,
) -> str:
    if candidates and spoken_name:
        names = ", ".join(str(c.get("name", "")) for c in candidates[:4])
        if _is_hindi(language):
            return f"बिल #{tx_id} (₹{total:.2f}) किस ग्राहक के खाते में जोड़ें ({names}) या '{spoken_name}' नाम से नया ग्राहक बनाएं?"
        return f"Which customer should I add Bill #{tx_id} (₹{total:.2f}) to ({names}), or create new customer '{spoken_name}'?"
    if _is_hindi(language):
        return f"बिल #{tx_id} (₹{total:.2f}) किस ग्राहक के उधार (Credit) में जोड़ना है? ग्राहक का नाम बोलें या चुनें।"
    return f"Which customer's credit should I add Bill #{tx_id} (₹{total:.2f}) to? Say or select a customer name."


def format_credit_assigned_message(
    tx_id: int,
    amount: float,
    customer_name: str,
    new_outstanding: float,
    created_new: bool,
    language: str,
) -> str:
    if _is_hindi(language):
        prefix = f"नया ग्राहक '{customer_name}' बनाया गया। " if created_new else ""
        return f"{prefix}बिल #{tx_id} (₹{amount:.2f}) {customer_name} के उधार में जोड़ दिया गया। कुल बाकी: ₹{new_outstanding:.2f}।"
    prefix = f"Created new customer '{customer_name}'. " if created_new else ""
    return f"{prefix}Bill #{tx_id} (₹{amount:.2f}) added to {customer_name}'s credit. Outstanding balance: ₹{new_outstanding:.2f}."


def format_no_bill_for_credit_message(language: str) -> str:
    if _is_hindi(language):
        return "उधार में जोड़ने के लिए कोई कन्फर्म बिल नहीं है। पहले बिल पक्का करें।"
    return "No confirmed bill to add to credit. Confirm a bill first."


def format_credit_cancelled_message(language: str) -> str:
    if _is_hindi(language):
        return "ग्राहक चयन रद्द किया गया। आप अभी भी Bill Pay या Add to Credit चुन सकते हैं।"
    return "Customer selection cancelled. You can still choose Bill Pay or Add to Credit."
