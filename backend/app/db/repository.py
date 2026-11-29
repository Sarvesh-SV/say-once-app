from __future__ import annotations

from array import array
from contextlib import contextmanager
import difflib
import secrets
import sqlite3
import string
import threading
from typing import Iterator, Sequence

from app.auth import SessionUser, hash_password, verify_password
from app.db.models import (
    AliasLearnInput,
    AliasRecord,
    AliasSource,
    CommitLineInput,
    CommitResult,
    CustomerLedgerEntry,
    CustomerRecord,
    ItemCategory,
    ItemRecord,
    NewItemSeedInput,
    ShopRecord,
    TransactionLineRecord,
    TransactionRecord,
    UserRecord,
)
from app.db.schema import init_db
from app.nlp.normaliser import ensure_latin_transliteration, normalise_text
from app.nlp.quantities import convert_quantity, extract_pack_size, infer_item_category, normalise_pack_size


class RepositoryError(Exception):
    """Domain/repository error with HTTP-friendly status hint."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _generate_shop_code(length: int = 6) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(length))


class KiranaRepository:
    """Single SQLite repository enforcing strict shop_id scoping on all queries and writes."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10.0)
        self._conn.row_factory = sqlite3.Row
        init_db(self._conn)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Cursor]:
        with self._lock:
            cur = self._conn.cursor()
            try:
                cur.execute("BEGIN IMMEDIATE")
                yield cur
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
            finally:
                cur.close()

    # ------------------------------------------------------------------
    # Auth & Shop Management
    # ------------------------------------------------------------------
    def create_shop(
        self,
        *,
        shop_name: str,
        city: str,
        language: str,
        upi_id: str,
        username: str,
        password: str,
    ) -> tuple[ShopRecord, SessionUser]:
        clean_name = shop_name.strip()
        clean_user = username.strip()
        if not clean_name or not clean_user or not password:
            raise RepositoryError("Shop name, username, and password are required", 400)

        pw_hash = hash_password(password)
        with self._tx() as cur:
            shop_code = ""
            for _ in range(10):
                candidate = _generate_shop_code()
                exists = cur.execute(
                    "SELECT 1 FROM shops WHERE shop_code = ?", (candidate,)
                ).fetchone()
                if not exists:
                    shop_code = candidate
                    break
            if not shop_code:
                raise RepositoryError("Failed to allocate unique shop code", 500)

            cur.execute(
                """
                INSERT INTO shops (name, city, language, upi_id, shop_code)
                VALUES (?, ?, ?, ?, ?)
                """,
                (clean_name, city.strip(), language.strip() or "hi", upi_id.strip(), shop_code),
            )
            shop_id = int(cur.lastrowid)
            cur.execute(
                """
                INSERT INTO users (shop_id, username, password_hash, role)
                VALUES (?, ?, ?, 'owner')
                """,
                (shop_id, clean_user, pw_hash),
            )
            user_id = int(cur.lastrowid)

        shop = self.get_shop(shop_id)
        session = SessionUser(
            user_id=user_id,
            shop_id=shop.id,
            shop_code=shop.shop_code,
            username=clean_user,
            role="owner",
        )
        return shop, session

    def join_shop(
        self,
        *,
        shop_code: str,
        username: str,
        password: str,
    ) -> tuple[ShopRecord, SessionUser]:
        code = shop_code.strip().upper()
        clean_user = username.strip()
        if not code or not clean_user or not password:
            raise RepositoryError("Shop code, username, and password are required", 400)

        pw_hash = hash_password(password)
        with self._tx() as cur:
            shop_row = cur.execute(
                "SELECT * FROM shops WHERE shop_code = ?", (code,)
            ).fetchone()
            if not shop_row:
                raise RepositoryError("Invalid shop code", 404)
            shop_id = int(shop_row["id"])

            dup = cur.execute(
                "SELECT 1 FROM users WHERE shop_id = ? AND username = ?",
                (shop_id, clean_user),
            ).fetchone()
            if dup:
                raise RepositoryError("Username already exists in this shop", 409)

            cur.execute(
                """
                INSERT INTO users (shop_id, username, password_hash, role)
                VALUES (?, ?, ?, 'staff')
                """,
                (shop_id, clean_user, pw_hash),
            )
            user_id = int(cur.lastrowid)

        shop = self._row_to_shop(shop_row)
        session = SessionUser(
            user_id=user_id,
            shop_id=shop.id,
            shop_code=shop.shop_code,
            username=clean_user,
            role="staff",
        )
        return shop, session

    def login(
        self,
        *,
        shop_code: str,
        username: str,
        password: str,
    ) -> tuple[ShopRecord, SessionUser]:
        code = shop_code.strip().upper()
        clean_user = username.strip()
        with self._lock:
            shop_row = self._conn.execute(
                "SELECT * FROM shops WHERE shop_code = ?", (code,)
            ).fetchone()
            if not shop_row:
                raise RepositoryError("Invalid shop code or credentials", 401)
            user_row = self._conn.execute(
                "SELECT * FROM users WHERE shop_id = ? AND username = ?",
                (int(shop_row["id"]), clean_user),
            ).fetchone()
            if not user_row or not verify_password(password, user_row["password_hash"]):
                raise RepositoryError("Invalid shop code or credentials", 401)

        shop = self._row_to_shop(shop_row)
        session = SessionUser(
            user_id=int(user_row["id"]),
            shop_id=shop.id,
            shop_code=shop.shop_code,
            username=user_row["username"],
            role=user_row["role"],
        )
        return shop, session

    def get_shop(self, shop_id: int) -> ShopRecord:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM shops WHERE id = ?", (shop_id,)
            ).fetchone()
            if not row:
                raise RepositoryError("Shop not found", 404)
            return self._row_to_shop(row)

    def update_shop_settings(
        self,
        shop_id: int,
        *,
        name: str | None = None,
        city: str | None = None,
        language: str | None = None,
        upi_id: str | None = None,
    ) -> ShopRecord:
        with self._tx() as cur:
            row = cur.execute("SELECT * FROM shops WHERE id = ?", (shop_id,)).fetchone()
            if not row:
                raise RepositoryError("Shop not found", 404)
            cur.execute(
                """
                UPDATE shops
                SET name = ?, city = ?, language = ?, upi_id = ?
                WHERE id = ?
                """,
                (
                    name.strip() if name is not None else row["name"],
                    city.strip() if city is not None else row["city"],
                    language.strip() if language is not None else row["language"],
                    upi_id.strip() if upi_id is not None else row["upi_id"],
                    shop_id,
                ),
            )
        return self.get_shop(shop_id)

    def list_users(self, shop_id: int) -> list[UserRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, shop_id, username, role, created_at FROM users WHERE shop_id = ? ORDER BY id",
                (shop_id,),
            ).fetchall()
            return [
                UserRecord(
                    id=int(r["id"]),
                    shop_id=int(r["shop_id"]),
                    username=r["username"],
                    role=r["role"],
                    created_at=r["created_at"],
                )
                for r in rows
            ]

    # ------------------------------------------------------------------
    # Catalog Items & Aliases (strictly scoped by shop_id)
    # ------------------------------------------------------------------
    def list_items(
        self,
        shop_id: int,
        *,
        search: str | None = None,
        limit: int = 200,
    ) -> list[ItemRecord]:
        with self._lock:
            if search and search.strip():
                like = f"%{search.strip()}%"
                rows = self._conn.execute(
                    """
                    SELECT DISTINCT i.*
                    FROM items i
                    LEFT JOIN item_aliases a ON a.item_id = i.id AND a.shop_id = i.shop_id
                    WHERE i.shop_id = ? AND i.is_active = 1
                      AND (i.name LIKE ? COLLATE NOCASE OR a.spoken LIKE ? OR a.transliterated LIKE ? COLLATE NOCASE)
                    ORDER BY i.name ASC
                    LIMIT ?
                    """,
                    (shop_id, like, like, like, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM items
                    WHERE shop_id = ? AND is_active = 1
                    ORDER BY name ASC
                    LIMIT ?
                    """,
                    (shop_id, limit),
                ).fetchall()
            return [self._row_to_item(r) for r in rows]

    def get_top_items(self, shop_id: int, limit: int = 50) -> list[ItemRecord]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT i.*, COALESCE(SUM(tl.qty), 0) AS sold_qty
                FROM items i
                LEFT JOIN transaction_lines tl ON tl.item_id = i.id AND tl.shop_id = i.shop_id
                WHERE i.shop_id = ? AND i.is_active = 1
                GROUP BY i.id
                ORDER BY sold_qty DESC, i.id ASC
                LIMIT ?
                """,
                (shop_id, limit),
            ).fetchall()
            return [self._row_to_item(r) for r in rows]

    def get_item(self, shop_id: int, item_id: int) -> ItemRecord:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM items WHERE id = ? AND shop_id = ? AND is_active = 1",
                (item_id, shop_id),
            ).fetchone()
            if not row:
                raise RepositoryError("Item not found", 404)
            return self._row_to_item(row)

    def create_item(
        self,
        shop_id: int,
        *,
        name: str,
        category: ItemCategory | None = None,
        pack_size: str = "",
        unit: str = "pcs",
        price: float,
        stock: float | None = None,
        total_units: float | None = None,
        units_sold: float = 0.0,
        changed_by: int | None = None,
        source: str = "manual",
    ) -> ItemRecord:
        clean_name = name.strip()
        if not clean_name:
            raise RepositoryError("Item name is required", 400)
        if price < 0:
            raise RepositoryError("Price cannot be negative", 400)
        if total_units is not None and total_units < 0:
            raise RepositoryError("Total units cannot be negative", 400)
        if units_sold < 0:
            raise RepositoryError("Units sold cannot be negative", 400)
        if stock is not None and stock < 0:
            raise RepositoryError("Available units cannot be negative", 400)
        clean_unit = unit.strip() or "pcs"
        clean_pack = pack_size.strip()
        resolved_cat = infer_item_category(category, clean_unit, clean_pack)
        clean_sold = round(float(units_sold), 4)
        clean_total = round(float(total_units), 4) if total_units is not None else None
        if stock is not None:
            clean_stock: float | None = round(float(stock), 4)
        elif clean_total is not None:
            clean_stock = round(max(0.0, clean_total - clean_sold), 4)
        else:
            clean_stock = None

        with self._tx() as cur:
            dup = cur.execute(
                "SELECT id FROM items WHERE shop_id = ? AND LOWER(name) = LOWER(?) AND is_active = 1",
                (shop_id, clean_name),
            ).fetchone()
            if dup:
                raise RepositoryError(f"Item '{clean_name}' already exists", 409)

            cur.execute(
                """
                INSERT INTO items (shop_id, name, category, pack_size, unit, price, stock, total_units, units_sold, name_folded, name_spaced_folded, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                (
                    shop_id,
                    clean_name,
                    resolved_cat,
                    clean_pack,
                    clean_unit,
                    float(price),
                    clean_stock,
                    clean_total,
                    clean_sold,
                    normalise_text(clean_name),
                    normalise_text(clean_name, keep_spaces=True),
                ),
            )
            item_id = int(cur.lastrowid)
            cur.execute(
                """
                INSERT INTO price_history (shop_id, item_id, old_price, new_price, changed_by, source)
                VALUES (?, ?, NULL, ?, ?, ?)
                """,
                (shop_id, item_id, float(price), changed_by, source),
            )
        return self.get_item(shop_id, item_id)

    def update_item(
        self,
        shop_id: int,
        item_id: int,
        *,
        name: str | None = None,
        category: ItemCategory | None = None,
        pack_size: str | None = None,
        unit: str | None = None,
        price: float | None = None,
        stock: float | None = None,
        clear_stock: bool = False,
        total_units: float | None = None,
        clear_total_units: bool = False,
        units_sold: float | None = None,
        changed_by: int | None = None,
        source: str = "manual",
    ) -> ItemRecord:
        if price is not None and price < 0:
            raise RepositoryError("Price cannot be negative", 400)
        if total_units is not None and total_units < 0:
            raise RepositoryError("Total units cannot be negative", 400)
        if units_sold is not None and units_sold < 0:
            raise RepositoryError("Units sold cannot be negative", 400)
        if stock is not None and stock < 0:
            raise RepositoryError("Available units cannot be negative", 400)

        with self._tx() as cur:
            row = cur.execute(
                "SELECT * FROM items WHERE id = ? AND shop_id = ? AND is_active = 1",
                (item_id, shop_id),
            ).fetchone()
            if not row:
                raise RepositoryError("Item not found", 404)

            keys = set(row.keys())
            cur_total = (
                float(row["total_units"])
                if "total_units" in keys and row["total_units"] is not None
                else None
            )
            cur_sold = (
                float(row["units_sold"])
                if "units_sold" in keys and row["units_sold"] is not None
                else 0.0
            )
            cur_stock = float(row["stock"]) if row["stock"] is not None else None

            new_name = name.strip() if name is not None else row["name"]
            new_unit = unit.strip() if unit is not None else row["unit"]
            new_pack = pack_size.strip() if pack_size is not None else row["pack_size"]
            new_cat = (
                category
                if category in ("loose", "packaged", "counted")
                else row["category"]
            )
            new_price = float(price) if price is not None else float(row["price"])
            new_total = (
                None
                if clear_total_units
                else (round(float(total_units), 4) if total_units is not None else cur_total)
            )
            new_sold = (
                round(float(units_sold), 4) if units_sold is not None else cur_sold
            )
            if clear_stock:
                new_stock: float | None = None
            elif stock is not None:
                new_stock = round(float(stock), 4)
            elif total_units is not None and new_total is not None:
                new_stock = round(max(0.0, new_total - new_sold), 4)
            else:
                new_stock = cur_stock

            cur.execute(
                """
                UPDATE items
                SET name = ?, category = ?, pack_size = ?, unit = ?, price = ?,
                    stock = ?, total_units = ?, units_sold = ?,
                    name_folded = ?, name_spaced_folded = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND shop_id = ?
                """,
                (
                    new_name,
                    new_cat,
                    new_pack,
                    new_unit,
                    new_price,
                    new_stock,
                    new_total,
                    new_sold,
                    normalise_text(new_name),
                    normalise_text(new_name, keep_spaces=True),
                    item_id,
                    shop_id,
                ),
            )
            if price is not None and float(row["price"]) != new_price:
                cur.execute(
                    """
                    INSERT INTO price_history (shop_id, item_id, old_price, new_price, changed_by, source)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (shop_id, item_id, float(row["price"]), new_price, changed_by, source),
                )
        return self.get_item(shop_id, item_id)

    def delete_item(self, shop_id: int, item_id: int) -> None:
        with self._tx() as cur:
            row = cur.execute(
                "SELECT id FROM items WHERE id = ? AND shop_id = ? AND is_active = 1",
                (item_id, shop_id),
            ).fetchone()
            if not row:
                raise RepositoryError("Item not found", 404)
            cur.execute(
                "DELETE FROM item_aliases WHERE shop_id = ? AND item_id = ?",
                (shop_id, item_id),
            )
            cur.execute(
                "DELETE FROM items WHERE id = ? AND shop_id = ?",
                (item_id, shop_id),
            )

    def list_aliases(
        self, shop_id: int, item_id: int | None = None
    ) -> list[AliasRecord]:
        with self._lock:
            if item_id is not None:
                rows = self._conn.execute(
                    """
                    SELECT * FROM item_aliases
                    WHERE shop_id = ? AND item_id = ?
                    ORDER BY id ASC
                    """,
                    (shop_id, item_id),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT a.*
                    FROM item_aliases a
                    JOIN items i ON i.id = a.item_id
                    WHERE a.shop_id = ? AND i.is_active = 1
                    ORDER BY a.id ASC
                    """,
                    (shop_id,),
                ).fetchall()
            return [self._row_to_alias(r) for r in rows]

    def list_aliases_for_items(
        self, shop_id: int, item_ids: Sequence[int]
    ) -> dict[int, list[AliasRecord]]:
        ids = [int(i) for i in item_ids]
        if not ids:
            return {}
        placeholders = ",".join("?" for _ in ids)
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT * FROM item_aliases
                WHERE shop_id = ? AND item_id IN ({placeholders})
                ORDER BY id ASC
                """,
                (shop_id, *ids),
            ).fetchall()
        grouped: dict[int, list[AliasRecord]] = {i: [] for i in ids}
        for r in rows:
            rec = self._row_to_alias(r)
            grouped.setdefault(rec.item_id, []).append(rec)
        return grouped

    def _insert_alias_if_free(
        self,
        cur: sqlite3.Cursor,
        shop_id: int,
        *,
        item_id: int,
        spoken: str,
        transliterated: str,
        folded: str,
        lang: str,
        source: AliasSource,
    ) -> tuple[AliasRecord, bool]:
        """Insert alias inside an open transaction if folded key is unused, enforcing Latin transliteration."""
        existing = cur.execute(
            "SELECT * FROM item_aliases WHERE shop_id = ? AND folded = ?",
            (shop_id, folded),
        ).fetchone()
        if existing:
            return self._row_to_alias(existing), False

        clean_spoken = spoken.strip()
        clean_trans = ensure_latin_transliteration(transliterated or clean_spoken)
        cur.execute(
            """
            INSERT INTO item_aliases (shop_id, item_id, spoken, transliterated, folded, lang, source)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (shop_id, item_id, clean_spoken, clean_trans, folded, lang, source),
        )
        created_row = cur.execute(
            "SELECT * FROM item_aliases WHERE id = ?", (int(cur.lastrowid),)
        ).fetchone()
        return self._row_to_alias(created_row), True

    def add_alias(
        self,
        shop_id: int,
        *,
        item_id: int,
        spoken: str,
        transliterated: str,
        folded: str,
        lang: str = "hi",
        source: AliasSource = "learned",
    ) -> tuple[AliasRecord | None, bool]:
        """Add alias if item belongs to shop and folded form is not mapped elsewhere."""
        if not folded:
            return None, False

        with self._tx() as cur:
            item_row = cur.execute(
                "SELECT id FROM items WHERE id = ? AND shop_id = ? AND is_active = 1",
                (item_id, shop_id),
            ).fetchone()
            if not item_row:
                raise RepositoryError("Item not found in shop", 404)

            return self._insert_alias_if_free(
                cur,
                shop_id,
                item_id=item_id,
                spoken=spoken,
                transliterated=transliterated,
                folded=folded,
                lang=lang,
                source=source,
            )

    def remove_alias(self, shop_id: int, alias_id: int) -> None:
        with self._tx() as cur:
            res = cur.execute(
                "DELETE FROM item_aliases WHERE id = ? AND shop_id = ?",
                (alias_id, shop_id),
            )
            if res.rowcount == 0:
                raise RepositoryError("Alias not found", 404)

    def merge_items(
        self, shop_id: int, *, source_item_id: int, target_item_id: int
    ) -> ItemRecord:
        if source_item_id == target_item_id:
            raise RepositoryError("Source and target items must differ", 400)
        with self._tx() as cur:
            src = cur.execute(
                "SELECT * FROM items WHERE id = ? AND shop_id = ? AND is_active = 1",
                (source_item_id, shop_id),
            ).fetchone()
            tgt = cur.execute(
                "SELECT * FROM items WHERE id = ? AND shop_id = ? AND is_active = 1",
                (target_item_id, shop_id),
            ).fetchone()
            if not src or not tgt:
                raise RepositoryError("Source or target item not found", 404)

            src_aliases = cur.execute(
                "SELECT * FROM item_aliases WHERE shop_id = ? AND item_id = ?",
                (shop_id, source_item_id),
            ).fetchall()
            for a in src_aliases:
                conflict = cur.execute(
                    "SELECT id FROM item_aliases WHERE shop_id = ? AND folded = ? AND item_id != ?",
                    (shop_id, a["folded"], source_item_id),
                ).fetchone()
                if conflict:
                    cur.execute("DELETE FROM item_aliases WHERE id = ?", (a["id"],))
                else:
                    cur.execute(
                        "UPDATE item_aliases SET item_id = ? WHERE id = ?",
                        (target_item_id, a["id"]),
                    )
            cur.execute(
                "UPDATE transaction_lines SET item_id = ? WHERE shop_id = ? AND item_id = ?",
                (target_item_id, shop_id, source_item_id),
            )
            src_keys = set(src.keys())
            tgt_keys = set(tgt.keys())
            src_unit = str(src["unit"])
            tgt_unit = str(tgt["unit"])
            tgt_cat = str(tgt["category"]) if "category" in tgt_keys else "loose"

            def _in_tgt_unit(val: float) -> float:
                if src_unit != tgt_unit and tgt_cat in ("loose", "counted"):
                    conv = convert_quantity(val, src_unit, tgt_unit)
                    if conv is not None:
                        return conv
                return val

            src_sold = float(src["units_sold"]) if "units_sold" in src_keys and src["units_sold"] is not None else 0.0
            tgt_sold = float(tgt["units_sold"]) if "units_sold" in tgt_keys and tgt["units_sold"] is not None else 0.0
            merged_sold = round(tgt_sold + _in_tgt_unit(src_sold), 4)

            src_total = float(src["total_units"]) if "total_units" in src_keys and src["total_units"] is not None else None
            tgt_total = float(tgt["total_units"]) if "total_units" in tgt_keys and tgt["total_units"] is not None else None
            if tgt_total is not None and src_total is not None:
                merged_total: float | None = round(tgt_total + _in_tgt_unit(src_total), 4)
            else:
                merged_total = tgt_total if tgt_total is not None else (round(_in_tgt_unit(src_total), 4) if src_total is not None else None)

            src_stock = float(src["stock"]) if src["stock"] is not None else None
            tgt_stock = float(tgt["stock"]) if tgt["stock"] is not None else None
            if tgt_stock is not None and src_stock is not None:
                merged_stock: float | None = round(tgt_stock + _in_tgt_unit(src_stock), 4)
            else:
                merged_stock = tgt_stock if tgt_stock is not None else (round(_in_tgt_unit(src_stock), 4) if src_stock is not None else None)

            cur.execute(
                """
                UPDATE items
                SET units_sold = ?, total_units = ?, stock = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND shop_id = ?
                """,
                (merged_sold, merged_total, merged_stock, target_item_id, shop_id),
            )
            cur.execute(
                "DELETE FROM items WHERE id = ? AND shop_id = ?",
                (source_item_id, shop_id),
            )
        return self.get_item(shop_id, target_item_id)

    def get_price_history(self, shop_id: int, item_id: int) -> list[dict[str, object]]:
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id, item_id, old_price, new_price, changed_by, source, changed_at
                FROM price_history
                WHERE shop_id = ? AND item_id = ?
                ORDER BY id DESC
                """,
                (shop_id, item_id),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Atomic Bill Commit & Sales Summary
    # ------------------------------------------------------------------
    def commit_bill(
        self,
        shop_id: int,
        *,
        user_id: int | None,
        thread_id: str,
        lines: list[CommitLineInput],
        new_items: list[NewItemSeedInput] | None = None,
        aliases_to_learn: list[AliasLearnInput] | None = None,
    ) -> CommitResult:
        if not lines:
            raise RepositoryError("Cannot commit an empty bill", 400)

        created_item_ids: list[int] = []
        created_items: list[ItemRecord] = []
        learned_aliases: list[AliasRecord] = []
        line_item_map: dict[str, int] = {}

        with self._tx() as cur:
            # 1. Create any newly discovered catalog items
            for new_spec in new_items or []:
                spec_name = new_spec.name.strip()
                spec_pack = normalise_pack_size(new_spec.pack_size)
                existing_item = cur.execute(
                    "SELECT * FROM items WHERE shop_id = ? AND LOWER(name) = LOWER(?) AND is_active = 1",
                    (shop_id, spec_name),
                ).fetchone()
                if existing_item:
                    existing_pack = normalise_pack_size(
                        existing_item["pack_size"] if "pack_size" in existing_item.keys() else ""
                    )
                    if spec_pack and existing_pack and spec_pack != existing_pack:
                        raw_pack = new_spec.pack_size.strip()
                        if raw_pack and extract_pack_size(spec_name) != spec_pack:
                            spec_name = f"{spec_name} {raw_pack}"
                        existing_item = cur.execute(
                            "SELECT * FROM items WHERE shop_id = ? AND LOWER(name) = LOWER(?) AND is_active = 1",
                            (shop_id, spec_name),
                        ).fetchone()
                if existing_item:
                    item_id = int(existing_item["id"])
                    line_item_map[new_spec.line_id] = item_id
                else:
                    new_stock = new_spec.stock
                    if new_stock is None and new_spec.total_units is not None:
                        new_stock = round(max(0.0, float(new_spec.total_units)), 4)
                    cur.execute(
                        """
                        INSERT INTO items (shop_id, name, category, pack_size, unit, price, stock, total_units, units_sold, name_folded, name_spaced_folded, is_active)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, 1)
                        """,
                        (
                            shop_id,
                            spec_name,
                            new_spec.category,
                            new_spec.pack_size.strip(),
                            new_spec.unit.strip() or "pcs",
                            float(new_spec.price),
                            new_stock,
                            new_spec.total_units,
                            normalise_text(spec_name),
                            normalise_text(spec_name, keep_spaces=True),
                        ),
                    )
                    item_id = int(cur.lastrowid)
                    line_item_map[new_spec.line_id] = item_id
                    created_item_ids.append(item_id)
                    cur.execute(
                        """
                        INSERT INTO price_history (shop_id, item_id, old_price, new_price, changed_by, source)
                        VALUES (?, ?, NULL, ?, ?, 'bill_commit')
                        """,
                        (shop_id, item_id, float(new_spec.price), user_id),
                    )

                # Add initial alias if folded isn't taken elsewhere
                if new_spec.folded:
                    alias_rec, created = self._insert_alias_if_free(
                        cur,
                        shop_id,
                        item_id=item_id,
                        spoken=new_spec.spoken,
                        transliterated=new_spec.transliterated,
                        folded=new_spec.folded,
                        lang=new_spec.lang,
                        source=new_spec.source,
                    )
                    if created:
                        learned_aliases.append(alias_rec)

            # 2. Compute authoritative totals in code & validate item ownership
            computed_lines: list[tuple[CommitLineInput, int | None, float]] = []
            item_meta_by_id: dict[int, tuple[str, str]] = {}
            total_amount = 0.0
            for ln in lines:
                resolved_item_id = (
                    ln.item_id
                    if ln.item_id is not None
                    else line_item_map.get(ln.line_id or "")
                )
                if resolved_item_id is not None:
                    own = cur.execute(
                        "SELECT id, unit, category FROM items WHERE id = ? AND shop_id = ? AND is_active = 1",
                        (resolved_item_id, shop_id),
                    ).fetchone()
                    if not own:
                        raise RepositoryError(f"Item {resolved_item_id} does not belong to shop", 403)
                    item_meta_by_id[resolved_item_id] = (
                        str(own["unit"]),
                        str(own["category"]) if "category" in own.keys() else "loose",
                    )
                line_total = round(float(ln.qty) * float(ln.unit_price), 2)
                total_amount = round(total_amount + line_total, 2)
                computed_lines.append((ln, resolved_item_id, line_total))

            # 3. Insert transaction + lines + update units_sold and deduct available stock if tracked
            cur.execute(
                """
                INSERT INTO transactions (shop_id, user_id, thread_id, total_amount, payment_status)
                VALUES (?, ?, ?, ?, 'confirmed')
                """,
                (shop_id, user_id, thread_id, total_amount),
            )
            tx_id = int(cur.lastrowid)

            for ln, resolved_item_id, line_total in computed_lines:
                cur.execute(
                    """
                    INSERT INTO transaction_lines
                    (shop_id, transaction_id, item_id, item_name, spoken, category, qty, unit, unit_price, line_total, is_one_off)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        shop_id,
                        tx_id,
                        resolved_item_id,
                        ln.item_name,
                        ln.spoken,
                        ln.category,
                        float(ln.qty),
                        ln.unit,
                        float(ln.unit_price),
                        line_total,
                        1 if ln.is_one_off else 0,
                    ),
                )
                if resolved_item_id is not None:
                    sold_qty = float(ln.qty)
                    item_meta = item_meta_by_id.get(resolved_item_id)
                    if item_meta is not None:
                        item_unit, item_cat = item_meta
                        if ln.unit != item_unit and item_cat in ("loose", "counted"):
                            conv = convert_quantity(sold_qty, ln.unit, item_unit)
                            if conv is not None:
                                sold_qty = conv
                    cur.execute(
                        """
                        UPDATE items
                        SET units_sold = ROUND(COALESCE(units_sold, 0) + ?, 4),
                            stock = CASE WHEN stock IS NOT NULL THEN ROUND(MAX(0, stock - ?), 4) ELSE NULL END,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = ? AND shop_id = ?
                        """,
                        (sold_qty, sold_qty, resolved_item_id, shop_id),
                    )

            for iid in created_item_ids:
                item_row = cur.execute("SELECT * FROM items WHERE id = ?", (iid,)).fetchone()
                if item_row:
                    created_items.append(self._row_to_item(item_row))

            # 4. Learn mapped aliases for existing items (guarding conflicts)
            for al in aliases_to_learn or []:
                if not al.folded:
                    continue
                own = cur.execute(
                    "SELECT id FROM items WHERE id = ? AND shop_id = ? AND is_active = 1",
                    (al.item_id, shop_id),
                ).fetchone()
                if not own:
                    continue
                alias_rec, created = self._insert_alias_if_free(
                    cur,
                    shop_id,
                    item_id=al.item_id,
                    spoken=al.spoken,
                    transliterated=al.transliterated,
                    folded=al.folded,
                    lang=al.lang,
                    source=al.source,
                )
                if created:
                    learned_aliases.append(alias_rec)

        tx = self.get_transaction(shop_id, tx_id)
        return CommitResult(
            transaction=tx,
            created_items=created_items,
            learned_aliases=learned_aliases,
            line_item_map=line_item_map,
        )

    def get_transaction(self, shop_id: int, transaction_id: int) -> TransactionRecord:
        with self._lock:
            tx_row = self._conn.execute(
                "SELECT * FROM transactions WHERE id = ? AND shop_id = ?",
                (transaction_id, shop_id),
            ).fetchone()
            if not tx_row:
                raise RepositoryError("Transaction not found", 404)
            line_rows = self._conn.execute(
                "SELECT * FROM transaction_lines WHERE transaction_id = ? AND shop_id = ? ORDER BY id ASC",
                (transaction_id, shop_id),
            ).fetchall()
            keys = set(tx_row.keys())
            return TransactionRecord(
                id=int(tx_row["id"]),
                shop_id=int(tx_row["shop_id"]),
                user_id=int(tx_row["user_id"]) if tx_row["user_id"] is not None else None,
                thread_id=tx_row["thread_id"],
                total_amount=float(tx_row["total_amount"]),
                payment_status=tx_row["payment_status"],
                customer_id=(
                    int(tx_row["customer_id"])
                    if "customer_id" in keys and tx_row["customer_id"] is not None
                    else None
                ),
                customer_name=str(tx_row["customer_name"]) if "customer_name" in keys and tx_row["customer_name"] else "",
                created_at=tx_row["created_at"],
                lines=[
                    TransactionLineRecord(
                        id=int(lr["id"]),
                        shop_id=int(lr["shop_id"]),
                        transaction_id=int(lr["transaction_id"]),
                        item_id=int(lr["item_id"]) if lr["item_id"] is not None else None,
                        item_name=lr["item_name"],
                        spoken=lr["spoken"],
                        category=lr["category"] if "category" in lr.keys() else "loose",
                        qty=float(lr["qty"]),
                        unit=lr["unit"],
                        unit_price=float(lr["unit_price"]),
                        line_total=float(lr["line_total"]),
                        is_one_off=bool(lr["is_one_off"]),
                    )
                    for lr in line_rows
                ],
            )

    def list_transactions(self, shop_id: int, limit: int = 50) -> list[TransactionRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id FROM transactions WHERE shop_id = ? ORDER BY id DESC LIMIT ?",
                (shop_id, limit),
            ).fetchall()
        return [self.get_transaction(shop_id, int(r["id"])) for r in rows]

    def get_sales_summary(self, shop_id: int, days: int = 1) -> dict[str, object]:
        days_clamped = max(1, min(int(days), 365))
        window_expr = f"-{days_clamped - 1} days"
        with self._lock:
            agg = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS bill_count,
                    COALESCE(SUM(total_amount), 0.0) AS total_revenue
                FROM transactions
                WHERE shop_id = ?
                  AND DATE(created_at) >= DATE('now', ?)
                """,
                (shop_id, window_expr),
            ).fetchone()
            top_rows = self._conn.execute(
                """
                SELECT
                    tl.item_name,
                    tl.unit,
                    SUM(tl.qty) AS total_qty,
                    SUM(tl.line_total) AS total_sales
                FROM transaction_lines tl
                JOIN transactions t ON t.id = tl.transaction_id
                WHERE tl.shop_id = ?
                  AND DATE(t.created_at) >= DATE('now', ?)
                GROUP BY tl.item_name, tl.unit
                ORDER BY total_sales DESC
                LIMIT 10
                """,
                (shop_id, window_expr),
            ).fetchall()
            return {
                "days": days_clamped,
                "bill_count": int(agg["bill_count"]),
                "total_revenue": round(float(agg["total_revenue"]), 2),
                "top_items": [
                    {
                        "item_name": r["item_name"],
                        "unit": r["unit"],
                        "total_qty": round(float(r["total_qty"]), 3),
                        "total_sales": round(float(r["total_sales"]), 2),
                    }
                    for r in top_rows
                ],
            }

    # ------------------------------------------------------------------
    # Customer Credit Management
    # ------------------------------------------------------------------
    def list_customers(
        self,
        shop_id: int,
        *,
        search: str | None = None,
        limit: int = 200,
    ) -> list[CustomerRecord]:
        with self._lock:
            q = (search or "").strip()
            if q:
                like = f"%{q}%"
                digits = "".join(ch for ch in q if ch.isdigit())
                id_val = int(digits) if digits and q.upper().lstrip("#").startswith(("C", "#")) or q.isdigit() else -1
                rows = self._conn.execute(
                    """
                    SELECT * FROM customers
                    WHERE shop_id = ?
                      AND (name LIKE ? COLLATE NOCASE OR phone LIKE ? OR id = ?)
                    ORDER BY outstanding_amount DESC, name ASC
                    LIMIT ?
                    """,
                    (shop_id, like, like, id_val, limit),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    """
                    SELECT * FROM customers
                    WHERE shop_id = ?
                    ORDER BY outstanding_amount DESC, name ASC
                    LIMIT ?
                    """,
                    (shop_id, limit),
                ).fetchall()
            return [self._row_to_customer(r) for r in rows]

    def get_customer_credit_summary(self, shop_id: int) -> dict[str, object]:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT
                    COUNT(*) AS total_customers,
                    COALESCE(SUM(outstanding_amount), 0.0) AS total_outstanding,
                    COALESCE(SUM(total_purchased), 0.0) AS total_credit_sales,
                    SUM(CASE WHEN outstanding_amount > 0 THEN 1 ELSE 0 END) AS due_customers
                FROM customers
                WHERE shop_id = ?
                """,
                (shop_id,),
            ).fetchone()
            return {
                "total_customers": int(row["total_customers"] or 0),
                "total_outstanding": round(float(row["total_outstanding"] or 0.0), 2),
                "total_credit_sales": round(float(row["total_credit_sales"] or 0.0), 2),
                "due_customers": int(row["due_customers"] or 0),
            }

    def get_customer(self, shop_id: int, customer_id: int) -> CustomerRecord:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM customers WHERE id = ? AND shop_id = ?",
                (customer_id, shop_id),
            ).fetchone()
            if not row:
                raise RepositoryError("Customer not found", 404)
            return self._row_to_customer(row)

    def create_customer(
        self,
        shop_id: int,
        *,
        name: str,
        phone: str = "",
        outstanding_amount: float = 0.0,
        user_id: int | None = None,
    ) -> CustomerRecord:
        clean_name = " ".join(name.strip().split())
        if not clean_name:
            raise RepositoryError("Customer name is required", 400)
        if outstanding_amount < 0:
            raise RepositoryError("Outstanding amount cannot be negative", 400)
        clean_phone = phone.strip()
        opening = round(float(outstanding_amount), 2)
        folded = normalise_text(clean_name)

        with self._tx() as cur:
            dup = cur.execute(
                "SELECT id FROM customers WHERE shop_id = ? AND LOWER(name) = LOWER(?)",
                (shop_id, clean_name),
            ).fetchone()
            if dup:
                raise RepositoryError(f"Customer '{clean_name}' already exists", 409)

            cur.execute(
                """
                INSERT INTO customers (shop_id, name, name_folded, phone, purchase_count, outstanding_amount, total_purchased)
                VALUES (?, ?, ?, ?, 0, ?, ?)
                """,
                (shop_id, clean_name, folded, clean_phone, opening, opening),
            )
            cust_id = int(cur.lastrowid)
            if opening > 0:
                cur.execute(
                    """
                    INSERT INTO customer_credit_ledger (shop_id, customer_id, transaction_id, entry_type, amount, note, created_by)
                    VALUES (?, ?, NULL, 'credit_added', ?, 'Opening balance', ?)
                    """,
                    (shop_id, cust_id, opening, user_id),
                )
        return self.get_customer(shop_id, cust_id)

    def update_customer(
        self,
        shop_id: int,
        customer_id: int,
        *,
        name: str | None = None,
        phone: str | None = None,
    ) -> CustomerRecord:
        with self._tx() as cur:
            row = cur.execute(
                "SELECT * FROM customers WHERE id = ? AND shop_id = ?",
                (customer_id, shop_id),
            ).fetchone()
            if not row:
                raise RepositoryError("Customer not found", 404)

            new_name = " ".join(name.strip().split()) if name is not None else str(row["name"])
            if not new_name:
                raise RepositoryError("Customer name is required", 400)
            if new_name.lower() != str(row["name"]).lower():
                dup = cur.execute(
                    "SELECT id FROM customers WHERE shop_id = ? AND LOWER(name) = LOWER(?) AND id != ?",
                    (shop_id, new_name, customer_id),
                ).fetchone()
                if dup:
                    raise RepositoryError(f"Customer '{new_name}' already exists", 409)

            new_phone = phone.strip() if phone is not None else str(row["phone"])
            cur.execute(
                """
                UPDATE customers
                SET name = ?, name_folded = ?, phone = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND shop_id = ?
                """,
                (new_name, normalise_text(new_name), new_phone, customer_id, shop_id),
            )
            if new_name != str(row["name"]):
                cur.execute(
                    "UPDATE transactions SET customer_name = ? WHERE shop_id = ? AND customer_id = ?",
                    (new_name, shop_id, customer_id),
                )
        return self.get_customer(shop_id, customer_id)

    def delete_customer(self, shop_id: int, customer_id: int) -> None:
        with self._tx() as cur:
            row = cur.execute(
                "SELECT id, outstanding_amount FROM customers WHERE id = ? AND shop_id = ?",
                (customer_id, shop_id),
            ).fetchone()
            if not row:
                raise RepositoryError("Customer not found", 404)
            if float(row["outstanding_amount"]) > 0:
                raise RepositoryError(
                    "Cannot delete customer with outstanding credit balance", 409
                )
            cur.execute(
                "UPDATE transactions SET customer_id = NULL WHERE shop_id = ? AND customer_id = ?",
                (shop_id, customer_id),
            )
            cur.execute(
                "DELETE FROM customers WHERE id = ? AND shop_id = ?",
                (customer_id, shop_id),
            )

    def find_customer_candidates(
        self, shop_id: int, query: str
    ) -> tuple[CustomerRecord | None, list[CustomerRecord]]:
        """Match a spoken/typed customer query against shop customers.

        Returns (exact_or_unique_match, candidate_list).
        """
        raw = " ".join(query.strip().split())
        if not raw:
            return None, []
        q_low = raw.lower()
        q_fold = normalise_text(raw)
        customers = self.list_customers(shop_id, limit=500)
        if not customers:
            return None, []

        # 1. Exact case-insensitive or folded match
        for c in customers:
            if c.name.lower() == q_low or (q_fold and normalise_text(c.name) == q_fold):
                return c, [c]

        # 2. Word/prefix/substring matches
        word_matches: list[CustomerRecord] = []
        for c in customers:
            c_low = c.name.lower()
            c_tokens = c_low.split()
            c_fold = normalise_text(c.name)
            if (
                q_low in c_tokens
                or any(tok.startswith(q_low) for tok in c_tokens)
                or q_low in c_low
                or (q_fold and c_fold and (q_fold in c_fold or c_fold in q_fold))
            ):
                word_matches.append(c)

        if len(word_matches) == 1:
            return word_matches[0], word_matches
        if len(word_matches) > 1:
            return None, word_matches[:6]

        # 3. Fuzzy similarity fallback
        scored: list[tuple[float, CustomerRecord]] = []
        for c in customers:
            c_fold = normalise_text(c.name) or c.name.lower()
            target = q_fold or q_low
            score = difflib.SequenceMatcher(None, target, c_fold).ratio()
            for tok in c.name.lower().split():
                tok_score = difflib.SequenceMatcher(None, q_low, tok).ratio()
                if tok_score > score:
                    score = tok_score
            if score >= 0.72:
                scored.append((score, c))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        if len(scored) == 1 and scored[0][0] >= 0.88:
            return scored[0][1], [scored[0][1]]
        return None, [c for _, c in scored[:6]]

    def assign_transaction_credit(
        self,
        shop_id: int,
        *,
        transaction_id: int,
        customer_id: int,
        user_id: int | None = None,
    ) -> tuple[TransactionRecord, CustomerRecord]:
        with self._tx() as cur:
            tx_row = cur.execute(
                "SELECT * FROM transactions WHERE id = ? AND shop_id = ?",
                (transaction_id, shop_id),
            ).fetchone()
            if not tx_row:
                raise RepositoryError("Transaction not found", 404)
            if tx_row["payment_status"] == "credit" and tx_row["customer_id"] is not None:
                raise RepositoryError("Bill is already added to customer credit", 409)
            if tx_row["payment_status"] == "paid":
                raise RepositoryError("Bill is already marked as paid", 409)

            cust_row = cur.execute(
                "SELECT * FROM customers WHERE id = ? AND shop_id = ?",
                (customer_id, shop_id),
            ).fetchone()
            if not cust_row:
                raise RepositoryError("Customer not found", 404)

            bill_total = round(float(tx_row["total_amount"]), 2)
            cust_name = str(cust_row["name"])

            cur.execute(
                """
                UPDATE transactions
                SET payment_status = 'credit', customer_id = ?, customer_name = ?
                WHERE id = ? AND shop_id = ?
                """,
                (customer_id, cust_name, transaction_id, shop_id),
            )
            cur.execute(
                """
                UPDATE customers
                SET purchase_count = purchase_count + 1,
                    outstanding_amount = ROUND(outstanding_amount + ?, 2),
                    total_purchased = ROUND(total_purchased + ?, 2),
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND shop_id = ?
                """,
                (bill_total, bill_total, customer_id, shop_id),
            )
            cur.execute(
                """
                INSERT INTO customer_credit_ledger
                (shop_id, customer_id, transaction_id, entry_type, amount, note, created_by)
                VALUES (?, ?, ?, 'credit_added', ?, ?, ?)
                """,
                (shop_id, customer_id, transaction_id, bill_total, f"Bill #{transaction_id}", user_id),
            )

        return self.get_transaction(shop_id, transaction_id), self.get_customer(shop_id, customer_id)

    def mark_transaction_paid(
        self,
        shop_id: int,
        *,
        transaction_id: int,
    ) -> TransactionRecord:
        with self._tx() as cur:
            tx_row = cur.execute(
                "SELECT * FROM transactions WHERE id = ? AND shop_id = ?",
                (transaction_id, shop_id),
            ).fetchone()
            if not tx_row:
                raise RepositoryError("Transaction not found", 404)
            if tx_row["payment_status"] == "credit":
                raise RepositoryError(
                    "Bill is already on credit; settle via customer credit payment", 409
                )
            cur.execute(
                "UPDATE transactions SET payment_status = 'paid' WHERE id = ? AND shop_id = ?",
                (transaction_id, shop_id),
            )
        return self.get_transaction(shop_id, transaction_id)

    def record_customer_payment(
        self,
        shop_id: int,
        *,
        customer_id: int,
        amount: float,
        note: str = "",
        user_id: int | None = None,
    ) -> tuple[CustomerRecord, CustomerLedgerEntry]:
        pay_amount = round(float(amount), 2)
        if pay_amount <= 0:
            raise RepositoryError("Payment amount must be greater than 0", 400)

        with self._tx() as cur:
            cust_row = cur.execute(
                "SELECT * FROM customers WHERE id = ? AND shop_id = ?",
                (customer_id, shop_id),
            ).fetchone()
            if not cust_row:
                raise RepositoryError("Customer not found", 404)

            current_out = round(float(cust_row["outstanding_amount"]), 2)
            if current_out <= 0:
                raise RepositoryError("Customer has no outstanding balance", 400)
            if pay_amount > current_out + 0.01:
                raise RepositoryError(
                    f"Payment ₹{pay_amount:.2f} exceeds outstanding balance ₹{current_out:.2f}",
                    400,
                )

            applied = min(pay_amount, current_out)
            new_out = round(max(0.0, current_out - applied), 2)
            cur.execute(
                """
                UPDATE customers
                SET outstanding_amount = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND shop_id = ?
                """,
                (new_out, customer_id, shop_id),
            )
            cur.execute(
                """
                INSERT INTO customer_credit_ledger
                (shop_id, customer_id, transaction_id, entry_type, amount, note, created_by)
                VALUES (?, ?, NULL, 'payment_received', ?, ?, ?)
                """,
                (shop_id, customer_id, applied, note.strip() or "Payment received", user_id),
            )
            entry_id = int(cur.lastrowid)
            entry_row = cur.execute(
                "SELECT * FROM customer_credit_ledger WHERE id = ?", (entry_id,)
            ).fetchone()

        return self.get_customer(shop_id, customer_id), self._row_to_ledger_entry(entry_row)

    def list_customer_ledger(
        self, shop_id: int, customer_id: int, limit: int = 100
    ) -> list[CustomerLedgerEntry]:
        self.get_customer(shop_id, customer_id)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM customer_credit_ledger
                WHERE shop_id = ? AND customer_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (shop_id, customer_id, limit),
            ).fetchall()
            return [self._row_to_ledger_entry(r) for r in rows]

    def list_customer_transactions(
        self, shop_id: int, customer_id: int, limit: int = 50
    ) -> list[TransactionRecord]:
        self.get_customer(shop_id, customer_id)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT id FROM transactions
                WHERE shop_id = ? AND customer_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (shop_id, customer_id, limit),
            ).fetchall()
        return [self.get_transaction(shop_id, int(r["id"])) for r in rows]

    # ------------------------------------------------------------------
    # Persisted Text Embeddings
    # ------------------------------------------------------------------
    def get_embeddings(
        self, model_key: str, texts: Sequence[str]
    ) -> dict[str, list[float]]:
        """Load cached embedding vectors from SQLite for the given model_key and texts."""
        unique_texts = list(dict.fromkeys(t for t in texts if t))
        if not unique_texts:
            return {}

        result: dict[str, list[float]] = {}
        chunk_size = 400
        with self._lock:
            for start in range(0, len(unique_texts), chunk_size):
                chunk = unique_texts[start : start + chunk_size]
                placeholders = ",".join("?" for _ in chunk)
                rows = self._conn.execute(
                    f"""
                    SELECT text, dim, vector
                    FROM text_embeddings
                    WHERE model_key = ? AND text IN ({placeholders})
                    """,
                    (model_key, *chunk),
                ).fetchall()
                for row in rows:
                    dim = int(row["dim"])
                    blob = row["vector"]
                    arr = array("f")
                    arr.frombytes(blob)
                    if len(arr) == dim:
                        result[str(row["text"])] = list(arr)
        return result

    def upsert_embeddings(
        self, model_key: str, vectors_by_text: dict[str, list[float]]
    ) -> None:
        """Persist embedding vectors as float32 BLOBs in SQLite."""
        rows_to_write = [
            (model_key, text, len(vec), array("f", vec).tobytes())
            for text, vec in vectors_by_text.items()
            if text and vec
        ]
        if not rows_to_write:
            return
        with self._tx() as cur:
            cur.executemany(
                """
                INSERT OR REPLACE INTO text_embeddings (model_key, text, dim, vector)
                VALUES (?, ?, ?, ?)
                """,
                rows_to_write,
            )

    # ------------------------------------------------------------------
    # Row Mappers
    # ------------------------------------------------------------------
    @staticmethod
    def _row_to_shop(row: sqlite3.Row) -> ShopRecord:
        return ShopRecord(
            id=int(row["id"]),
            name=row["name"],
            city=row["city"],
            language=row["language"],
            upi_id=row["upi_id"],
            shop_code=row["shop_code"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_item(row: sqlite3.Row) -> ItemRecord:
        keys = set(row.keys())
        stock_val = float(row["stock"]) if row["stock"] is not None else None
        total_val = (
            float(row["total_units"])
            if "total_units" in keys and row["total_units"] is not None
            else None
        )
        sold_val = (
            float(row["units_sold"])
            if "units_sold" in keys and row["units_sold"] is not None
            else 0.0
        )
        return ItemRecord(
            id=int(row["id"]),
            shop_id=int(row["shop_id"]),
            name=row["name"],
            category=row["category"] if "category" in keys else "loose",
            pack_size=row["pack_size"] if "pack_size" in keys else "",
            unit=row["unit"],
            price=float(row["price"]),
            stock=stock_val,
            total_units=total_val,
            units_sold=sold_val,
            available_units=stock_val,
            name_folded=row["name_folded"] if "name_folded" in keys else "",
            name_spaced_folded=row["name_spaced_folded"] if "name_spaced_folded" in keys else "",
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_alias(row: sqlite3.Row) -> AliasRecord:
        return AliasRecord(
            id=int(row["id"]),
            shop_id=int(row["shop_id"]),
            item_id=int(row["item_id"]),
            spoken=row["spoken"],
            transliterated=row["transliterated"],
            folded=row["folded"],
            lang=row["lang"],
            source=row["source"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_customer(row: sqlite3.Row) -> CustomerRecord:
        cid = int(row["id"])
        return CustomerRecord(
            id=cid,
            shop_id=int(row["shop_id"]),
            customer_code=f"C-{cid:03d}",
            name=str(row["name"]),
            phone=str(row["phone"] or ""),
            purchase_count=int(row["purchase_count"] or 0),
            outstanding_amount=round(float(row["outstanding_amount"] or 0.0), 2),
            total_purchased=round(float(row["total_purchased"] or 0.0), 2),
            created_at=str(row["created_at"] or ""),
            updated_at=str(row["updated_at"] or ""),
        )

    @staticmethod
    def _row_to_ledger_entry(row: sqlite3.Row) -> CustomerLedgerEntry:
        return CustomerLedgerEntry(
            id=int(row["id"]),
            shop_id=int(row["shop_id"]),
            customer_id=int(row["customer_id"]),
            transaction_id=(
                int(row["transaction_id"]) if row["transaction_id"] is not None else None
            ),
            entry_type=row["entry_type"],
            amount=round(float(row["amount"] or 0.0), 2),
            note=str(row["note"] or ""),
            created_by=int(row["created_by"]) if row["created_by"] is not None else None,
            created_at=str(row["created_at"] or ""),
        )
