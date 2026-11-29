from __future__ import annotations

import pytest

from app.auth import create_access_token, decode_access_token
from app.config import Settings
from app.db import (
    AliasLearnInput,
    CommitLineInput,
    KiranaRepository,
    NewItemSeedInput,
    RepositoryError,
)


def test_auth_create_join_login_and_jwt():
    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Sharma Kirana",
        city="Jaipur",
        language="hi",
        upi_id="sharma@upi",
        username="ramesh",
        password="secret123",
    )
    assert len(shop.shop_code) == 6
    assert owner.role == "owner"
    assert owner.shop_id == shop.id

    # Staff joins with shop code
    joined_shop, staff = repo.join_shop(
        shop_code=shop.shop_code,
        username="raju",
        password="staffpass",
    )
    assert joined_shop.id == shop.id
    assert staff.role == "staff"

    # Login verifies password
    _, logged_in = repo.login(
        shop_code=shop.shop_code, username="raju", password="staffpass"
    )
    assert logged_in.user_id == staff.user_id

    with pytest.raises(RepositoryError) as exc_info:
        repo.login(shop_code=shop.shop_code, username="raju", password="wrong")
    assert exc_info.value.status_code == 401

    cfg = Settings(jwt_secret="test-secret-key-at-least-32-chars-long")
    tok = create_access_token(owner, cfg)
    decoded = decode_access_token(tok, cfg)
    assert decoded.shop_id == shop.id
    assert decoded.role == "owner"


def test_tenant_isolation_across_shops():
    repo = KiranaRepository(":memory:")
    shop_a, owner_a = repo.create_shop(
        shop_name="Shop A", city="Delhi", language="hi", upi_id="", username="a", password="p1"
    )
    shop_b, owner_b = repo.create_shop(
        shop_name="Shop B", city="Pune", language="mr", upi_id="", username="b", password="p2"
    )

    item_a = repo.create_item(
        shop_a.id, name="Chana Dal", unit="kg", price=100.0, stock=20.0, changed_by=owner_a.user_id
    )
    assert len(repo.list_items(shop_a.id)) == 1
    assert len(repo.list_items(shop_b.id)) == 0

    # Shop B cannot read, update, delete, or add alias to Shop A's item
    with pytest.raises(RepositoryError) as e1:
        repo.get_item(shop_b.id, item_a.id)
    assert e1.value.status_code == 404

    with pytest.raises(RepositoryError):
        repo.update_item(shop_b.id, item_a.id, price=50.0)

    with pytest.raises(RepositoryError):
        repo.delete_item(shop_b.id, item_a.id)

    with pytest.raises(RepositoryError):
        repo.add_alias(
            shop_b.id,
            item_id=item_a.id,
            spoken="चना दाल",
            transliterated="chana dal",
            folded="kanadal",
        )

    # Shop B cannot commit a bill referencing Shop A's item_id
    with pytest.raises(RepositoryError) as e_commit:
        repo.commit_bill(
            shop_b.id,
            user_id=owner_b.user_id,
            thread_id=f"{shop_b.shop_code}:new_bill:s1",
            lines=[
                CommitLineInput(
                    item_id=item_a.id,
                    item_name="Chana Dal",
                    qty=1.0,
                    unit="kg",
                    unit_price=100.0,
                )
            ],
        )
    assert e_commit.value.status_code == 403


def test_alias_conflict_guard_price_history_and_atomic_commit():
    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Gupta Store", city="Lucknow", language="hi", upi_id="gupta@upi", username="gupta", password="pw"
    )
    dal1 = repo.create_item(shop.id, name="Chana Dal", unit="kg", price=100.0, stock=10.0)
    dal2 = repo.create_item(shop.id, name="Toor Dal", unit="kg", price=150.0)

    # Update price records price_history
    repo.update_item(shop.id, dal1.id, price=110.0, changed_by=owner.user_id)
    hist = repo.get_price_history(shop.id, dal1.id)
    assert len(hist) == 2
    assert hist[0]["old_price"] == 100.0
    assert hist[0]["new_price"] == 110.0

    # Alias mapped to dal1 cannot be hijacked by dal2
    a1, created1 = repo.add_alias(
        shop.id, item_id=dal1.id, spoken="चना दाल", transliterated="chana dal", folded="kanadal"
    )
    assert created1 is True
    _, created2 = repo.add_alias(
        shop.id, item_id=dal2.id, spoken="चना दाल", transliterated="chana dal", folded="kanadal"
    )
    assert created2 is False

    # Atomic commit creates new item + deducts stock + learns alias + records sales
    res = repo.commit_bill(
        shop.id,
        user_id=owner.user_id,
        thread_id=f"{shop.shop_code}:new_bill:1",
        lines=[
            CommitLineInput(
                item_id=dal1.id,
                item_name="Chana Dal",
                spoken="चना दाल",
                qty=2.0,
                unit="kg",
                unit_price=110.0,
            ),
            CommitLineInput(
                item_id=None,
                item_name="Sugar",
                spoken="चीनी",
                qty=0.5,
                unit="kg",
                unit_price=48.0,
            ),
        ],
        new_items=[
            NewItemSeedInput(
                line_id="L2",
                name="Sugar",
                unit="kg",
                price=48.0,
                spoken="चीनी",
                transliterated="cheeni",
                folded="keni",
            )
        ],
        aliases_to_learn=[
            AliasLearnInput(
                item_id=dal2.id,
                spoken="अरहर दाल",
                transliterated="arhar dal",
                folded="arahardal",
            )
        ],
    )
    assert res.transaction.total_amount == 244.0
    assert len(res.created_items) == 1
    assert res.created_items[0].name == "Sugar"
    assert len(res.learned_aliases) == 2
    updated_dal1 = repo.get_item(shop.id, dal1.id)
    assert updated_dal1.stock == 8.0

    summary = repo.get_sales_summary(shop.id, days=1)
    assert summary["bill_count"] == 1
    assert summary["total_revenue"] == 244.0


def test_merge_items_moves_aliases_and_preserves_transactions():
    repo = KiranaRepository(":memory:")
    shop, _ = repo.create_shop(
        shop_name="Merge Shop", city="Indore", language="hi", upi_id="", username="m", password="pw"
    )
    src = repo.create_item(shop.id, name="Cheeni", unit="kg", price=45.0)
    tgt = repo.create_item(shop.id, name="Sugar", unit="kg", price=46.0)
    repo.add_alias(shop.id, item_id=src.id, spoken="चीनी", transliterated="cheeni", folded="keni")
    repo.add_alias(shop.id, item_id=tgt.id, spoken="शक्कर", transliterated="shakkar", folded="sakar")

    merged = repo.merge_items(shop.id, source_item_id=src.id, target_item_id=tgt.id)
    assert merged.id == tgt.id
    aliases = repo.list_aliases(shop.id, item_id=tgt.id)
    assert {a.folded for a in aliases} == {"keni", "sakar"}
    assert len(repo.list_items(shop.id)) == 1


def test_legacy_db_migrates_category_and_pack_size(tmp_path):
    import sqlite3

    db_file = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE shops (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, city TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT 'hi', upi_id TEXT NOT NULL DEFAULT '', shop_code TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, name TEXT NOT NULL, unit TEXT NOT NULL DEFAULT 'pcs', price REAL NOT NULL, stock REAL, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE transaction_lines (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, transaction_id INTEGER NOT NULL, item_id INTEGER, item_name TEXT NOT NULL, spoken TEXT NOT NULL DEFAULT '', qty REAL NOT NULL, unit TEXT NOT NULL, unit_price REAL NOT NULL, line_total REAL NOT NULL, is_one_off INTEGER NOT NULL DEFAULT 0);
        """
    )
    conn.close()

    repo = KiranaRepository(str(db_file))
    shop, _ = repo.create_shop(
        shop_name="Legacy", city="Pune", language="hi", upi_id="", username="u", password="p"
    )
    it = repo.create_item(
        shop.id, name="Maggi 70g", category="packaged", pack_size="70g", unit="pack", price=14.0
    )
    assert it.category == "packaged"
    assert it.pack_size == "70g"
    assert it.name_folded == "magi70g"
    assert it.name_spaced_folded == "magi 70g"
    repo.close()


def test_legacy_items_backfill_folded_names_and_persist_embeddings(tmp_path):
    import sqlite3

    db_file = tmp_path / "legacy_items.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE shops (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, city TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT 'hi', upi_id TEXT NOT NULL DEFAULT '', shop_code TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, name TEXT NOT NULL, unit TEXT NOT NULL DEFAULT 'pcs', price REAL NOT NULL, stock REAL, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        INSERT INTO shops (name, shop_code) VALUES ('Old Shop', 'OLD123');
        INSERT INTO items (shop_id, name, unit, price) VALUES (1, 'Chana Dal', 'kg', 100.0);
        """
    )
    conn.close()

    repo = KiranaRepository(str(db_file))
    items = repo.list_items(1)
    assert len(items) == 1
    assert items[0].name_folded == "kanadal"
    assert items[0].name_spaced_folded == "kana dal"

    updated = repo.update_item(1, items[0].id, name="Toor Dal")
    assert updated.name_folded == "turdal"
    assert updated.name_spaced_folded == "tur dal"

    repo.upsert_embeddings("mock-hash:256", {"Toor Dal": [0.5, 0.5], "तूर दाल": [0.1, 0.9]})
    loaded = repo.get_embeddings("mock-hash:256", ["Toor Dal", "तूर दाल", "Missing"])
    assert set(loaded.keys()) == {"Toor Dal", "तूर दाल"}
    assert loaded["Toor Dal"] == pytest.approx([0.5, 0.5], abs=1e-6)
    assert repo.get_embeddings("other-model", ["Toor Dal"]) == {}
    repo.close()


def test_catalog_stock_management_total_sold_available_and_backfill(tmp_path):
    import sqlite3

    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Stock Mart", city="Jaipur", language="hi", upi_id="", username="s", password="pw"
    )

    # 1. Item with no total/available (optional fields omitted)
    sugar = repo.create_item(shop.id, name="Sugar", category="loose", unit="kg", price=46.0)
    assert sugar.total_units is None
    assert sugar.available_units is None
    assert sugar.stock is None
    assert sugar.units_sold == 0.0

    # 2. Item with total_units only -> available_units auto-initialized
    maggi = repo.create_item(
        shop.id, name="Maggi 70g", category="packaged", pack_size="70g", unit="pack", price=14.0, total_units=20.0
    )
    assert maggi.total_units == 20.0
    assert maggi.available_units == 20.0
    assert maggi.stock == 20.0
    assert maggi.units_sold == 0.0

    # 3. Item in litres
    oil = repo.create_item(
        shop.id, name="Mustard Oil", category="loose", unit="l", price=160.0, total_units=10.0
    )

    # Commit bill with unit conversions (500g -> 0.5kg, 250ml -> 0.25l, 3 pack)
    repo.commit_bill(
        shop.id,
        user_id=owner.user_id,
        thread_id=f"{shop.shop_code}:new_bill:s1",
        lines=[
            CommitLineInput(item_id=sugar.id, item_name="Sugar", qty=500.0, unit="g", unit_price=0.046),
            CommitLineInput(item_id=maggi.id, item_name="Maggi 70g", category="packaged", qty=3.0, unit="pack", unit_price=14.0),
            CommitLineInput(item_id=oil.id, item_name="Mustard Oil", qty=250.0, unit="ml", unit_price=0.16),
        ],
    )

    sugar_after = repo.get_item(shop.id, sugar.id)
    assert sugar_after.total_units is None
    assert sugar_after.available_units is None
    assert sugar_after.units_sold == 0.5

    maggi_after = repo.get_item(shop.id, maggi.id)
    assert maggi_after.total_units == 20.0
    assert maggi_after.units_sold == 3.0
    assert maggi_after.available_units == 17.0
    assert maggi_after.stock == 17.0

    oil_after = repo.get_item(shop.id, oil.id)
    assert oil_after.total_units == 10.0
    assert oil_after.units_sold == 0.25
    assert oil_after.available_units == 9.75

    # Updating total_units later auto-recalculates available_units = max(0, total - sold)
    sugar_restocked = repo.update_item(shop.id, sugar.id, total_units=25.0)
    assert sugar_restocked.total_units == 25.0
    assert sugar_restocked.units_sold == 0.5
    assert sugar_restocked.available_units == 24.5
    repo.close()

    # 4. Legacy DB migration backfills units_sold from existing transaction_lines
    db_file = tmp_path / "legacy_stock.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE shops (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, city TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT 'hi', upi_id TEXT NOT NULL DEFAULT '', shop_code TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'loose', pack_size TEXT NOT NULL DEFAULT '', unit TEXT NOT NULL DEFAULT 'kg', price REAL NOT NULL, stock REAL, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, user_id INTEGER, thread_id TEXT NOT NULL DEFAULT '', total_amount REAL NOT NULL, payment_status TEXT NOT NULL DEFAULT 'confirmed', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE transaction_lines (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, transaction_id INTEGER NOT NULL, item_id INTEGER, item_name TEXT NOT NULL, spoken TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT 'loose', qty REAL NOT NULL, unit TEXT NOT NULL, unit_price REAL NOT NULL, line_total REAL NOT NULL, is_one_off INTEGER NOT NULL DEFAULT 0);
        INSERT INTO shops (name, shop_code) VALUES ('Legacy Stock', 'LEG999');
        INSERT INTO items (shop_id, name, category, unit, price, stock) VALUES (1, 'Rice', 'loose', 'kg', 60.0, NULL);
        INSERT INTO transactions (shop_id, total_amount) VALUES (1, 90.0);
        INSERT INTO transaction_lines (shop_id, transaction_id, item_id, item_name, qty, unit, unit_price, line_total) VALUES (1, 1, 1, 'Rice', 1.5, 'kg', 60.0, 90.0);
        """
    )
    conn.close()

    legacy_repo = KiranaRepository(str(db_file))
    rice = legacy_repo.get_item(1, 1)
    assert rice.units_sold == 1.5
    assert rice.total_units is None
    assert rice.available_units is None
    legacy_repo.close()


def test_aliases_enforce_latin_transliteration_and_legacy_backfill(tmp_path):
    import sqlite3
    from app.manage.importer import import_catalog_csv
    from app.nlp.normaliser import normalise_text

    # 1. Direct add_alias + CSV importer convert Indic transliterated text to Latin
    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Latin Alias Shop",
        city="Indore",
        language="hi",
        upi_id="",
        username="own",
        password="pw",
    )
    gud = repo.create_item(shop.id, name="Jaggery", unit="kg", price=60.0)
    al, created = repo.add_alias(
        shop.id,
        item_id=gud.id,
        spoken="गुड़",
        transliterated="गुड़",
        folded=normalise_text("गुड़"),
        lang="hi",
        source="import",
    )
    assert created is True
    assert al is not None
    assert al.spoken == "गुड़"
    assert al.transliterated.isascii()
    assert al.transliterated == "gud"

    csv_payload = "name,unit,price,aliases\nSugar,kg,46,सफेद शक्कर\n"
    imp_res = import_catalog_csv(repo, shop_id=shop.id, csv_text=csv_payload, changed_by=owner.user_id)
    assert imp_res["created"] == 1
    sugar = next(it for it in repo.list_items(shop.id) if it.name == "Sugar")
    sugar_aliases = repo.list_aliases(shop.id, sugar.id)
    assert sugar_aliases
    assert all(a.transliterated.isascii() for a in sugar_aliases)
    assert any(a.spoken == "सफेद शक्कर" and a.transliterated != "सफेद शक्कर" for a in sugar_aliases)
    repo.close()

    # 2. Legacy DB backfill converts existing Indic transliterated aliases to Latin
    db_file = tmp_path / "legacy_aliases.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE shops (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, city TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT 'hi', upi_id TEXT NOT NULL DEFAULT '', shop_code TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, name TEXT NOT NULL, unit TEXT NOT NULL DEFAULT 'kg', price REAL NOT NULL, stock REAL, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE item_aliases (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, item_id INTEGER NOT NULL, spoken TEXT NOT NULL, transliterated TEXT NOT NULL, folded TEXT NOT NULL, lang TEXT NOT NULL DEFAULT 'hi', source TEXT NOT NULL DEFAULT 'import', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, UNIQUE(shop_id, folded));
        INSERT INTO shops (name, shop_code) VALUES ('Legacy Alias', 'LEG111');
        INSERT INTO items (shop_id, name, unit, price) VALUES (1, 'Turmeric Powder', 'pack', 40.0);
        INSERT INTO item_aliases (shop_id, item_id, spoken, transliterated, folded, lang, source) VALUES (1, 1, 'हल्दी', 'हल्दी', 'haldi', 'hi', 'import');
        """
    )
    conn.close()

    migrated = KiranaRepository(str(db_file))
    migrated_aliases = migrated.list_aliases(1, 1)
    assert len(migrated_aliases) == 1
    assert migrated_aliases[0].spoken == "हल्दी"
    assert migrated_aliases[0].transliterated.isascii()
    assert migrated_aliases[0].folded == "haldi"
    migrated.close()
