from __future__ import annotations

import json
import re
import secrets
import threading
from typing import Any

from app.db.repository import KiranaRepository, RepositoryError
from app.llm.base import LLMClient
from app.manage.importer import import_catalog_csv
from app.nlp.normaliser import ensure_latin_transliteration, is_partial_word, normalise_text
from app.nlp.quantities import normalise_unit


class PendingActionStore:
    """In-memory store for update/delete confirmation cards scoped by shop_id."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._actions: dict[str, dict[str, Any]] = {}

    def put(self, shop_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        action_id = secrets.token_hex(6)
        entry = {"action_id": action_id, "shop_id": shop_id, **payload}
        with self._lock:
            self._actions[action_id] = entry
        return entry

    def pop(self, shop_id: int, action_id: str) -> dict[str, Any] | None:
        with self._lock:
            entry = self._actions.get(action_id)
            if not entry or entry["shop_id"] != shop_id:
                return None
            return self._actions.pop(action_id)


class ManageAgentService:
    """ReAct Manage Agent with session-injected shop_id and confirm cards for updates/deletes."""

    def __init__(self, *, repo: KiranaRepository, llm: LLMClient) -> None:
        self._repo = repo
        self._llm = llm
        self.pending = PendingActionStore()

    def run(
        self,
        *,
        shop_id: int,
        user_id: int,
        role: str,
        request_text: str,
        language: str = "hi",
    ) -> dict[str, Any]:
        staged_confirmations: list[dict[str, Any]] = []
        tools = self._build_tools(
            shop_id=shop_id,
            user_id=user_id,
            role=role,
            staged_confirmations=staged_confirmations,
        )
        sys_prompt = (
            "You are the Inventory & Sales Manage assistant for an Indian kirana shop. "
            f"Respond concisely in language '{language}' using digits 0-9 for numbers. "
            "You never touch any active bill draft. "
            "When calling add_items or update_item, ALWAYS use English/Latin script (ASCII A-Z/0-9, never Devanagari or other regional scripts) for item names, even when replying to the user in another language. "
            "When adding a new item with add_items, ask the user to choose the category (loose, packaged, or counted) if not already specified. "
            "For update_item and delete_item, calling the tool creates a confirmation card for the user to approve; "
            "inform the user to tap Confirm on the card."
        )
        react_reply = self._llm.run_react_agent(
            system_prompt=sys_prompt,
            user_message=request_text,
            tools=tools,
        )
        if react_reply is not None:
            return {
                "reply": react_reply,
                "pending_confirmation": staged_confirmations[-1] if staged_confirmations else None,
            }

        # Deterministic offline dispatcher when LLM_PROVIDER=mock
        return self._run_mock_manage(
            shop_id=shop_id,
            user_id=user_id,
            role=role,
            request_text=request_text,
            language=language,
            staged_confirmations=staged_confirmations,
        )

    def confirm_action(
        self, *, shop_id: int, user_id: int, action_id: str
    ) -> dict[str, Any]:
        action = self.pending.pop(shop_id, action_id)
        if not action:
            raise RepositoryError("Pending confirmation not found or expired", 404)

        atype = action["action_type"]
        if atype == "update_item":
            params = action["params"]
            item = self._repo.update_item(
                shop_id,
                int(params["item_id"]),
                name=params.get("name"),
                category=params.get("category"),
                pack_size=params.get("pack_size"),
                unit=params.get("unit"),
                price=params.get("price"),
                stock=params.get("stock"),
                total_units=params.get("total_units"),
                units_sold=params.get("units_sold"),
                changed_by=user_id,
                source="manage_agent",
            )
            return {"status": "executed", "action_type": atype, "item": item.model_dump()}

        if atype == "delete_item":
            item_id = int(action["params"]["item_id"])
            self._repo.delete_item(shop_id, item_id)
            return {"status": "executed", "action_type": atype, "deleted_item_id": item_id}

        raise RepositoryError(f"Unknown action type: {atype}", 400)

    def cancel_action(self, *, shop_id: int, action_id: str) -> dict[str, Any]:
        action = self.pending.pop(shop_id, action_id)
        if not action:
            raise RepositoryError("Pending confirmation not found", 404)
        return {"status": "cancelled", "action_id": action_id}

    def _build_tools(
        self,
        *,
        shop_id: int,
        user_id: int,
        role: str,
        staged_confirmations: list[dict[str, Any]],
    ):
        repo = self._repo
        pending_store = self.pending

        from langchain_core.tools import tool

        @tool
        def search_inventory(query: str = "") -> str:
            """List or search shop inventory items by name or alias."""
            items = repo.list_items(shop_id, search=query or None, limit=50)
            return json.dumps([it.model_dump() for it in items], ensure_ascii=False)

        @tool
        def add_items(
            name: str,
            unit: str,
            price: float,
            category: str | None = None,
            pack_size: str = "",
            stock: float | None = None,
            total_units: float | None = None,
        ) -> str:
            """Add a new item to the shop inventory. category must be 'loose', 'packaged', or 'counted'."""
            norm_u = normalise_unit(unit)
            item = repo.create_item(
                shop_id,
                name=name,
                category=category if category in ("loose", "packaged", "counted") else None,  # type: ignore[arg-type]
                pack_size=pack_size,
                unit=norm_u,
                price=price,
                stock=stock,
                total_units=total_units,
                changed_by=user_id,
                source="manage_agent",
            )
            folded = normalise_text(name)
            if folded and not is_partial_word(name):
                repo.add_alias(
                    shop_id,
                    item_id=item.id,
                    spoken=name,
                    transliterated=ensure_latin_transliteration(name),
                    folded=folded,
                    lang="en",
                    source="llm",
                )
            return json.dumps(item.model_dump(), ensure_ascii=False)

        @tool
        def update_item(
            item_id: int,
            name: str | None = None,
            category: str | None = None,
            pack_size: str | None = None,
            unit: str | None = None,
            price: float | None = None,
            stock: float | None = None,
            total_units: float | None = None,
            units_sold: float | None = None,
        ) -> str:
            """Stage an item update for user confirmation (never mutates without confirm card)."""
            existing = repo.get_item(shop_id, item_id)
            card = pending_store.put(
                shop_id,
                {
                    "action_type": "update_item",
                    "item_id": existing.id,
                    "item_name": existing.name,
                    "summary": (
                        f"Update '{existing.name}': price={price if price is not None else existing.price}, "
                        f"unit={unit or existing.unit}, "
                        f"total={total_units if total_units is not None else existing.total_units}, "
                        f"available={stock if stock is not None else existing.stock}"
                    ),
                    "params": {
                        "item_id": existing.id,
                        "name": name,
                        "category": category if category in ("loose", "packaged", "counted") else None,
                        "pack_size": pack_size,
                        "unit": unit,
                        "price": price,
                        "stock": stock,
                        "total_units": total_units,
                        "units_sold": units_sold,
                    },
                },
            )
            staged_confirmations.append(card)
            return json.dumps({"requires_confirmation": True, "card": card}, ensure_ascii=False)

        @tool
        def delete_item(item_id: int) -> str:
            """Stage an item deletion for user confirmation (never deletes without confirm card)."""
            existing = repo.get_item(shop_id, item_id)
            card = pending_store.put(
                shop_id,
                {
                    "action_type": "delete_item",
                    "item_id": existing.id,
                    "item_name": existing.name,
                    "summary": f"Delete '{existing.name}' (Rs {existing.price}/{existing.unit})?",
                    "params": {"item_id": existing.id},
                },
            )
            staged_confirmations.append(card)
            return json.dumps({"requires_confirmation": True, "card": card}, ensure_ascii=False)

        @tool
        def remove_alias(alias_id: int) -> str:
            """Remove an alias from an item in this shop."""
            repo.remove_alias(shop_id, alias_id)
            return json.dumps({"removed_alias_id": alias_id})

        @tool
        def merge_items(source_item_id: int, target_item_id: int) -> str:
            """Merge source item's aliases and transaction links into target item."""
            merged = repo.merge_items(
                shop_id, source_item_id=source_item_id, target_item_id=target_item_id
            )
            return json.dumps(merged.model_dump(), ensure_ascii=False)

        @tool
        def get_sales_summary(days: int = 1) -> str:
            """Get parameterised SQL sales summary for the past N days."""
            return json.dumps(repo.get_sales_summary(shop_id, days=days), ensure_ascii=False)

        @tool
        def import_catalog(csv_text: str) -> str:
            """Import CSV catalog items (owner role only)."""
            if role != "owner":
                return json.dumps({"error": "Only shop owner can import catalog"})
            res = import_catalog_csv(
                repo, shop_id=shop_id, csv_text=csv_text, changed_by=user_id
            )
            return json.dumps(res, ensure_ascii=False)

        @tool
        def search_customers(query: str = "") -> str:
            """List or search shop customers and their credit balances."""
            customers = repo.list_customers(shop_id, search=query or None, limit=50)
            summary = repo.get_customer_credit_summary(shop_id)
            return json.dumps(
                {"summary": summary, "customers": [c.model_dump() for c in customers]},
                ensure_ascii=False,
            )

        @tool
        def add_customer(name: str, phone: str = "", outstanding_amount: float = 0.0) -> str:
            """Add a new customer to the shop credit book."""
            cust = repo.create_customer(
                shop_id,
                name=name,
                phone=phone,
                outstanding_amount=outstanding_amount,
                user_id=user_id,
            )
            return json.dumps(cust.model_dump(), ensure_ascii=False)

        @tool
        def record_customer_payment(customer_id: int, amount: float, note: str = "") -> str:
            """Record a payment received from a customer towards their outstanding credit."""
            cust, entry = repo.record_customer_payment(
                shop_id,
                customer_id=customer_id,
                amount=amount,
                note=note,
                user_id=user_id,
            )
            return json.dumps(
                {"customer": cust.model_dump(), "entry": entry.model_dump()},
                ensure_ascii=False,
            )

        return [
            search_inventory,
            add_items,
            update_item,
            delete_item,
            remove_alias,
            merge_items,
            get_sales_summary,
            import_catalog,
            search_customers,
            add_customer,
            record_customer_payment,
        ]

    def _run_mock_manage(
        self,
        *,
        shop_id: int,
        user_id: int,
        role: str,
        request_text: str,
        language: str,
        staged_confirmations: list[dict[str, Any]],
    ) -> dict[str, Any]:
        low = request_text.strip().lower()
        is_hi = language.startswith("hi")

        # 1. Sales summary
        if any(k in low for k in ("sales", "summary", "bikri", "kamai", "revenue")):
            days_m = re.search(r"(\d+)\s*day", low)
            days = int(days_m.group(1)) if days_m else 1
            summary = self._repo.get_sales_summary(shop_id, days=days)
            reply = (
                f"पिछले {days} दिन: {summary['bill_count']} बिल, कुल ₹{summary['total_revenue']:.2f}।"
                if is_hi
                else f"Past {days} day(s): {summary['bill_count']} bill(s), total ₹{summary['total_revenue']:.2f}."
            )
            return {"reply": reply, "pending_confirmation": None, "data": summary}

        # 1b. Customer credit summary / search
        if any(k in low for k in ("customer", "credit", "udhar", "khata")):
            custs = self._repo.list_customers(shop_id, limit=25)
            summary = self._repo.get_customer_credit_summary(shop_id)
            if not custs:
                return {
                    "reply": "अभी कोई ग्राहक नहीं जुड़ा है।" if is_hi else "No customers yet.",
                    "pending_confirmation": None,
                    "data": summary,
                }
            top_c = ", ".join(f"{c.name} (₹{c.outstanding_amount:.2f})" for c in custs[:8])
            return {
                "reply": (
                    f"ग्राहक ({summary['total_customers']}), कुल बाकी ₹{summary['total_outstanding']:.2f}: {top_c}"
                    if is_hi
                    else f"Customers ({summary['total_customers']}), total due ₹{summary['total_outstanding']:.2f}: {top_c}"
                ),
                "pending_confirmation": None,
                "data": summary,
            }

        # 2. Update price -> confirm card
        m_upd = re.search(r"(?:update|change|set)\s+(?:price\s+of\s+)?(.+?)\s+(?:to|at)\s+(\d+(?:\.\d+)?)", low)
        if m_upd:
            query_name, new_price = m_upd.group(1).strip(), float(m_upd.group(2))
            matches = self._repo.list_items(shop_id, search=query_name, limit=5)
            if not matches:
                return {
                    "reply": f"Item '{query_name}' not found.",
                    "pending_confirmation": None,
                }
            target = matches[0]
            card = self.pending.put(
                shop_id,
                {
                    "action_type": "update_item",
                    "item_id": target.id,
                    "item_name": target.name,
                    "summary": f"Update '{target.name}' price from ₹{target.price:g} to ₹{new_price:g}/{target.unit}",
                    "params": {"item_id": target.id, "price": new_price},
                },
            )
            return {
                "reply": f"कृपया '{target.name}' का नया रेट ₹{new_price:g} कन्फर्म करें।" if is_hi else f"Please confirm updating '{target.name}' price to ₹{new_price:g}.",
                "pending_confirmation": card,
            }

        # 3. Delete item -> confirm card
        m_del = re.search(r"(?:delete|remove)\s+(.+)", low)
        if m_del:
            query_name = m_del.group(1).strip()
            matches = self._repo.list_items(shop_id, search=query_name, limit=5)
            if not matches:
                return {"reply": f"Item '{query_name}' not found.", "pending_confirmation": None}
            target = matches[0]
            card = self.pending.put(
                shop_id,
                {
                    "action_type": "delete_item",
                    "item_id": target.id,
                    "item_name": target.name,
                    "summary": f"Delete '{target.name}' from catalog?",
                    "params": {"item_id": target.id},
                },
            )
            return {
                "reply": f"क्या '{target.name}' को लिस्ट से हटाना पक्का करें?" if is_hi else f"Confirm deleting '{target.name}'?",
                "pending_confirmation": card,
            }

        # 4. Add item directly
        m_add = re.search(r"add\s+(.+?)\s+(?:at|@|rs\.?)\s*(\d+(?:\.\d+)?)(?:\s*/\s*([a-zA-Z]+))?", low)
        if m_add:
            name = m_add.group(1).strip().title()
            price = float(m_add.group(2))
            unit = normalise_unit(m_add.group(3), default="pcs")
            item = self._repo.create_item(
                shop_id, name=name, unit=unit, price=price, changed_by=user_id, source="manage_agent"
            )
            folded = normalise_text(name)
            if folded and not is_partial_word(name):
                self._repo.add_alias(
                    shop_id,
                    item_id=item.id,
                    spoken=name,
                    transliterated=ensure_latin_transliteration(name),
                    folded=folded,
                    source="llm",
                )
            return {
                "reply": f"'{item.name}' (₹{item.price:g}/{item.unit}) जोड़ दिया गया।" if is_hi else f"Added '{item.name}' (₹{item.price:g}/{item.unit}).",
                "pending_confirmation": None,
                "data": item.model_dump(),
            }

        # 5. Search / list inventory
        q = ""
        m_search = re.search(r"(?:search|find|list|show)\s+(.+)", low)
        if m_search and m_search.group(1).strip() not in ("all", "items", "inventory", "catalog"):
            q = m_search.group(1).strip()
        items = self._repo.list_items(shop_id, search=q or None, limit=25)
        if not items:
            return {
                "reply": "कोई आइटम नहीं मिला।" if is_hi else "No matching inventory items found.",
                "pending_confirmation": None,
                "data": [],
            }
        lines = ", ".join(f"{it.name} (₹{it.price:g}/{it.unit})" for it in items[:10])
        return {
            "reply": f"इन्वेंटरी ({len(items)}): {lines}" if is_hi else f"Inventory ({len(items)}): {lines}",
            "pending_confirmation": None,
            "data": [it.model_dump() for it in items],
        }
