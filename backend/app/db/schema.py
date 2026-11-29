from __future__ import annotations

import sqlite3

from app.nlp.normaliser import ensure_latin_transliteration, normalise_text
from app.nlp.quantities import convert_quantity

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS shops (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    city TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'hi',
    upi_id TEXT NOT NULL DEFAULT '',
    shop_code TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    username TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('owner', 'staff')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(shop_id, username)
);

CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'loose' CHECK(category IN ('loose', 'packaged', 'counted')),
    pack_size TEXT NOT NULL DEFAULT '',
    unit TEXT NOT NULL DEFAULT 'pcs',
    price REAL NOT NULL CHECK(price >= 0),
    stock REAL,
    total_units REAL,
    units_sold REAL NOT NULL DEFAULT 0,
    name_folded TEXT NOT NULL DEFAULT '',
    name_spaced_folded TEXT NOT NULL DEFAULT '',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(shop_id, name)
);

CREATE TABLE IF NOT EXISTS item_aliases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    spoken TEXT NOT NULL,
    transliterated TEXT NOT NULL,
    folded TEXT NOT NULL,
    lang TEXT NOT NULL DEFAULT 'hi',
    source TEXT NOT NULL CHECK(source IN ('seed', 'llm', 'learned', 'import')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(shop_id, folded)
);

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    old_price REAL,
    new_price REAL NOT NULL,
    changed_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    thread_id TEXT NOT NULL DEFAULT '',
    total_amount REAL NOT NULL CHECK(total_amount >= 0),
    payment_status TEXT NOT NULL DEFAULT 'confirmed',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS transaction_lines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    item_id INTEGER REFERENCES items(id) ON DELETE SET NULL,
    item_name TEXT NOT NULL,
    spoken TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'loose',
    qty REAL NOT NULL CHECK(qty > 0),
    unit TEXT NOT NULL,
    unit_price REAL NOT NULL CHECK(unit_price >= 0),
    line_total REAL NOT NULL CHECK(line_total >= 0),
    is_one_off INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_users_shop ON users(shop_id);
CREATE INDEX IF NOT EXISTS idx_items_shop_active ON items(shop_id, is_active);
CREATE INDEX IF NOT EXISTS idx_aliases_shop_folded ON item_aliases(shop_id, folded);
CREATE INDEX IF NOT EXISTS idx_aliases_item ON item_aliases(item_id);
CREATE INDEX IF NOT EXISTS idx_price_history_item ON price_history(shop_id, item_id);
CREATE INDEX IF NOT EXISTS idx_tx_shop_created ON transactions(shop_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tx_lines_tx ON transaction_lines(transaction_id);

CREATE TABLE IF NOT EXISTS text_embeddings (
    model_key TEXT NOT NULL,
    text TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector BLOB NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (model_key, text)
);

CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    name_folded TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    purchase_count INTEGER NOT NULL DEFAULT 0,
    outstanding_amount REAL NOT NULL DEFAULT 0,
    total_purchased REAL NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(shop_id, name)
);

CREATE TABLE IF NOT EXISTS customer_credit_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    shop_id INTEGER NOT NULL REFERENCES shops(id) ON DELETE CASCADE,
    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    transaction_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
    entry_type TEXT NOT NULL CHECK(entry_type IN ('credit_added', 'payment_received')),
    amount REAL NOT NULL CHECK(amount >= 0),
    note TEXT NOT NULL DEFAULT '',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_customers_shop ON customers(shop_id, name);
CREATE INDEX IF NOT EXISTS idx_credit_ledger_cust ON customer_credit_ledger(shop_id, customer_id, id DESC);
"""


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_SQL)
    # Lightweight additive migrations for existing SQLite DBs
    item_cols = {row[1] for row in conn.execute("PRAGMA table_info(items)").fetchall()}
    if "category" not in item_cols:
        conn.execute(
            "ALTER TABLE items ADD COLUMN category TEXT NOT NULL DEFAULT 'loose' "
            "CHECK(category IN ('loose', 'packaged', 'counted'))"
        )
    if "pack_size" not in item_cols:
        conn.execute("ALTER TABLE items ADD COLUMN pack_size TEXT NOT NULL DEFAULT ''")
    if "name_folded" not in item_cols:
        conn.execute("ALTER TABLE items ADD COLUMN name_folded TEXT NOT NULL DEFAULT ''")
    if "name_spaced_folded" not in item_cols:
        conn.execute("ALTER TABLE items ADD COLUMN name_spaced_folded TEXT NOT NULL DEFAULT ''")
    if "total_units" not in item_cols:
        conn.execute("ALTER TABLE items ADD COLUMN total_units REAL")
    if "units_sold" not in item_cols:
        conn.execute("ALTER TABLE items ADD COLUMN units_sold REAL NOT NULL DEFAULT 0")
        hist_rows = conn.execute(
            """
            SELECT tl.item_id, tl.qty, tl.unit, i.unit AS item_unit, i.category AS item_category
            FROM transaction_lines tl
            JOIN items i ON i.id = tl.item_id AND i.shop_id = tl.shop_id
            WHERE tl.item_id IS NOT NULL
            """
        ).fetchall()
        sold_totals: dict[int, float] = {}
        for hr in hist_rows:
            iid = int(hr[0])
            q = float(hr[1])
            tl_u = str(hr[2])
            it_u = str(hr[3])
            it_cat = str(hr[4])
            if tl_u != it_u and it_cat in ("loose", "counted"):
                conv = convert_quantity(q, tl_u, it_u)
                if conv is not None:
                    q = conv
            sold_totals[iid] = round(sold_totals.get(iid, 0.0) + q, 4)
        for iid, total_sold in sold_totals.items():
            conn.execute(
                "UPDATE items SET units_sold = ? WHERE id = ?",
                (total_sold, iid),
            )

    # Backfill folded name columns for existing rows created before this migration
    missing_folded = conn.execute(
        "SELECT id, name FROM items WHERE (name_folded = '' OR name_spaced_folded = '') AND name != ''"
    ).fetchall()
    for row in missing_folded:
        item_id, raw_name = int(row[0]), str(row[1])
        conn.execute(
            "UPDATE items SET name_folded = ?, name_spaced_folded = ? WHERE id = ?",
            (
                normalise_text(raw_name),
                normalise_text(raw_name, keep_spaces=True),
                item_id,
            ),
        )

    tl_cols = {row[1] for row in conn.execute("PRAGMA table_info(transaction_lines)").fetchall()}
    if "category" not in tl_cols:
        conn.execute(
            "ALTER TABLE transaction_lines ADD COLUMN category TEXT NOT NULL DEFAULT 'loose'"
        )

    tx_cols = {row[1] for row in conn.execute("PRAGMA table_info(transactions)").fetchall()}
    if "customer_id" not in tx_cols:
        conn.execute(
            "ALTER TABLE transactions ADD COLUMN customer_id INTEGER REFERENCES customers(id) ON DELETE SET NULL"
        )
    if "customer_name" not in tx_cols:
        conn.execute(
            "ALTER TABLE transactions ADD COLUMN customer_name TEXT NOT NULL DEFAULT ''"
        )

    # Backfill any legacy item_aliases whose transliterated column stored Indic script
    alias_rows = conn.execute(
        "SELECT id, spoken, transliterated, folded FROM item_aliases"
    ).fetchall()
    for arow in alias_rows:
        aid = int(arow[0])
        raw_sp = str(arow[1] or "")
        raw_tr = str(arow[2] or "")
        raw_fl = str(arow[3] or "")
        latin_tr = ensure_latin_transliteration(raw_tr or raw_sp)
        if latin_tr and latin_tr != raw_tr:
            new_fl = raw_fl or normalise_text(latin_tr or raw_sp)
            conn.execute(
                "UPDATE item_aliases SET transliterated = ?, folded = ? WHERE id = ?",
                (latin_tr, new_fl, aid),
            )

    conn.commit()
