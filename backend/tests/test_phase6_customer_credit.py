from __future__ import annotations

import sqlite3
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import KiranaRepository
from app.db.repository import RepositoryError
from app.embeddings import DeterministicHashEmbeddingProvider
from app.graph import BillingGraphService
from app.llm import MockLLMClient
from app.main import create_app
from app.nlp import ItemResolver, normalise_text


def _make_graph_service():
    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Credit Kirana",
        city="Jaipur",
        language="en",
        upi_id="credit@upi",
        username="owner",
        password="pw",
    )
    dal = repo.create_item(shop.id, name="Chana Dal", category="loose", unit="kg", price=100.0)
    repo.add_alias(
        shop.id,
        item_id=dal.id,
        spoken="chana dal",
        transliterated="chana dal",
        folded=normalise_text("chana dal"),
    )
    llm = MockLLMClient()
    resolver = ItemResolver(DeterministicHashEmbeddingProvider())
    svc = BillingGraphService(repo=repo, llm=llm, resolver=resolver)
    return repo, shop, owner, llm, svc


def test_repository_customer_credit_lifecycle_and_legacy_migration(tmp_path):
    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Ramesh Mart",
        city="Pune",
        language="en",
        upi_id="",
        username="own",
        password="pw",
    )
    other_shop, _ = repo.create_shop(
        shop_name="Other Mart",
        city="Delhi",
        language="en",
        upi_id="",
        username="own2",
        password="pw2",
    )

    # Create customer with optional opening balance
    ramesh = repo.create_customer(
        shop.id,
        name="Ramesh Kumar",
        phone="9876543210",
        outstanding_amount=50.0,
        user_id=owner.user_id,
    )
    assert ramesh.customer_code == f"C-{ramesh.id:03d}"
    assert ramesh.outstanding_amount == 50.0
    assert ramesh.total_purchased == 50.0
    assert ramesh.purchase_count == 0

    # Duplicate customer name rejected (case-insensitive)
    with pytest.raises(RepositoryError):
        repo.create_customer(shop.id, name="ramesh kumar")

    # Tenant isolation
    with pytest.raises(RepositoryError):
        repo.get_customer(other_shop.id, ramesh.id)

    # Commit bill and assign to Ramesh's credit
    sugar = repo.create_item(shop.id, name="Sugar", category="loose", unit="kg", price=45.0)
    from app.db.models import CommitLineInput

    res = repo.commit_bill(
        shop.id,
        user_id=owner.user_id,
        thread_id="t1",
        lines=[
            CommitLineInput(
                line_id="L1",
                item_id=sugar.id,
                item_name="Sugar",
                spoken="sugar",
                category="loose",
                qty=2.0,
                unit="kg",
                unit_price=45.0,
            )
        ],
    )
    tx, updated = repo.assign_transaction_credit(
        shop.id,
        transaction_id=res.transaction.id,
        customer_id=ramesh.id,
        user_id=owner.user_id,
    )
    assert tx.payment_status == "credit"
    assert tx.customer_id == ramesh.id
    assert tx.customer_name == "Ramesh Kumar"
    assert updated.purchase_count == 1
    assert updated.outstanding_amount == 140.0
    assert updated.total_purchased == 140.0

    # Cannot credit the same bill twice or mark it paid after crediting
    with pytest.raises(RepositoryError):
        repo.assign_transaction_credit(shop.id, transaction_id=tx.id, customer_id=ramesh.id)
    with pytest.raises(RepositoryError):
        repo.mark_transaction_paid(shop.id, transaction_id=tx.id)

    # Cannot delete customer with outstanding balance
    with pytest.raises(RepositoryError):
        repo.delete_customer(shop.id, ramesh.id)

    # Record partial then full payment
    after_p1, e1 = repo.record_customer_payment(
        shop.id, customer_id=ramesh.id, amount=100.0, note="Cash", user_id=owner.user_id
    )
    assert after_p1.outstanding_amount == 40.0
    assert after_p1.total_purchased == 140.0
    assert e1.entry_type == "payment_received"

    after_p2, _ = repo.record_customer_payment(
        shop.id, customer_id=ramesh.id, amount=40.0, note="UPI", user_id=owner.user_id
    )
    assert after_p2.outstanding_amount == 0.0

    ledger = repo.list_customer_ledger(shop.id, ramesh.id)
    assert len(ledger) == 4  # opening + bill + 2 payments
    repo.close()

    # Legacy DB migration adds customer_id / customer_name to existing transactions table
    db_file = tmp_path / "legacy_credit.db"
    conn = sqlite3.connect(str(db_file))
    conn.executescript(
        """
        CREATE TABLE shops (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, city TEXT NOT NULL DEFAULT '', language TEXT NOT NULL DEFAULT 'hi', upi_id TEXT NOT NULL DEFAULT '', shop_code TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL DEFAULT 'loose', pack_size TEXT NOT NULL DEFAULT '', unit TEXT NOT NULL DEFAULT 'kg', price REAL NOT NULL, stock REAL, is_active INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE transactions (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, user_id INTEGER, thread_id TEXT NOT NULL DEFAULT '', total_amount REAL NOT NULL, payment_status TEXT NOT NULL DEFAULT 'confirmed', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE transaction_lines (id INTEGER PRIMARY KEY AUTOINCREMENT, shop_id INTEGER NOT NULL, transaction_id INTEGER NOT NULL, item_id INTEGER, item_name TEXT NOT NULL, spoken TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT 'loose', qty REAL NOT NULL, unit TEXT NOT NULL, unit_price REAL NOT NULL, line_total REAL NOT NULL, is_one_off INTEGER NOT NULL DEFAULT 0);
        INSERT INTO shops (name, shop_code) VALUES ('Old Shop', 'OLD111');
        INSERT INTO transactions (shop_id, total_amount) VALUES (1, 120.0);
        """
    )
    conn.close()

    migrated = KiranaRepository(str(db_file))
    old_tx = migrated.get_transaction(1, 1)
    assert old_tx.customer_id is None
    assert old_tx.customer_name == ""
    c = migrated.create_customer(1, name="Suresh")
    credited_tx, cust_after = migrated.assign_transaction_credit(
        1, transaction_id=1, customer_id=c.id
    )
    assert credited_tx.payment_status == "credit"
    assert cust_after.outstanding_amount == 120.0
    migrated.close()


def test_voice_post_confirm_add_to_credit_and_bill_pay_flows():
    repo, shop, owner, _, svc = _make_graph_service()
    ramesh = repo.create_customer(shop.id, name="Ramesh")

    # 1. Voice bill -> confirm -> voice "okay add this bill to Ramesh credit"
    t1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc1",
        text="2 kg chana dal",
    )
    assert t1["phase"] == "ready"
    assert t1["total_amount"] == 200.0

    t2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc1",
        ui_action="confirm",
    )
    assert t2["phase"] == "committed"

    t3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc1",
        text="okay add this bill to Ramesh credit",
    )
    assert t3["phase"] == "credit_assigned"
    assert t3["committed_transaction"]["payment_status"] == "credit"
    assert t3["committed_transaction"]["customer_name"] == "Ramesh"
    assert t3["credit_customer"]["id"] == ramesh.id
    assert t3["credit_customer"]["outstanding_amount"] == 200.0
    assert t3["credit_customer"]["purchase_count"] == 1
    assert t3["credit_customer"]["total_purchased"] == 200.0

    # 2. Ambiguous credit name ("Ramesh" matches both "Ramesh" and "Ramesh Verma") -> asks, then resolves
    ramesh2 = repo.create_customer(shop.id, name="Ramesh Verma")
    svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc2",
        text="1 kg chana dal",
    )
    svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc2",
        ui_action="confirm",
    )
    ask_c = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc2",
        text="add to credit",
    )
    assert ask_c["phase"] == "awaiting_credit_customer"
    assert ask_c["open_questions"][0]["kind"] == "credit_customer"

    pick_c = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc2",
        text="Ramesh Verma",
    )
    assert pick_c["phase"] == "credit_assigned"
    assert pick_c["credit_customer"]["id"] == ramesh2.id
    assert pick_c["credit_customer"]["outstanding_amount"] == 100.0

    # 3. Bill Pay via voice after confirm -> marks paid and clears for next bill
    svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc3",
        text="1 kg chana dal",
    )
    c3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc3",
        ui_action="confirm",
    )
    tx3_id = c3["committed_transaction"]["id"]
    p3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc3",
        text="bill paid",
    )
    assert p3["phase"] == "paid"
    assert repo.get_transaction(shop.id, tx3_id).payment_status == "paid"

    # Next spoken items immediately start a fresh bill
    next_b = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="vc3",
        text="1 kg chana dal",
    )
    assert next_b["phase"] == "ready"
    assert next_b["total_amount"] == 100.0


def test_http_api_customers_and_post_confirm_credit_and_pay():
    cfg = Settings(
        database_path=":memory:",
        llm_provider="mock",
        embedding_provider="mock",
        jwt_secret="phase6-test-secret-key-32-chars-min",
    )
    with TestClient(create_app(cfg)) as client:
        s = client.post(
            "/api/auth/create-shop",
            json={"shop_name": "Credit HTTP", "language": "en", "username": "own", "password": "pw"},
        ).json()
        hdr = {"Authorization": f"Bearer {s['token']}"}

        client.post(
            "/api/inventory",
            headers=hdr,
            json={"name": "Chana Dal", "category": "loose", "unit": "kg", "price": 100.0},
        )

        # Create customer via API
        cust = client.post(
            "/api/customers",
            headers=hdr,
            json={"name": "Geeta Devi", "phone": "9998887776"},
        )
        assert cust.status_code == 200
        geeta = cust.json()
        assert geeta["customer_code"].startswith("C-")

        # Draft + confirm bill
        client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "hc1", "mode": "new_bill", "text": "2 kg Chana Dal"},
        )
        conf = client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "hc1", "mode": "new_bill", "ui_action": "confirm"},
        ).json()
        assert conf["phase"] == "committed"

        # Assign bill to Geeta Devi via ui_credit modal payload
        cred = client.post(
            "/api/turn/json",
            headers=hdr,
            json={
                "session_id": "hc1",
                "mode": "new_bill",
                "ui_credit": {"customer_id": geeta["id"]},
            },
        )
        assert cred.status_code == 200
        cd = cred.json()
        assert cd["phase"] == "credit_assigned"
        assert cd["credit_customer"]["outstanding_amount"] == 200.0
        assert cd["credit_customer"]["purchase_count"] == 1
        assert cd["credit_customer"]["total_purchased"] == 200.0

        # Check customer list & summary
        clist = client.get("/api/customers", headers=hdr).json()
        assert clist["summary"]["total_customers"] == 1
        assert clist["summary"]["total_outstanding"] == 200.0
        assert clist["summary"]["due_customers"] == 1

        # Record payment via API
        pay_res = client.post(
            f"/api/customers/{geeta['id']}/pay",
            headers=hdr,
            json={"amount": 150.0, "note": "Partial cash"},
        )
        assert pay_res.status_code == 200
        assert pay_res.json()["customer"]["outstanding_amount"] == 50.0

        # Bill Pay ui_action marks another committed bill as paid
        client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "hc2", "mode": "new_bill", "text": "1 kg Chana Dal"},
        )
        conf2 = client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "hc2", "mode": "new_bill", "ui_action": "confirm"},
        ).json()
        bp = client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "hc2", "mode": "new_bill", "ui_action": "bill_pay"},
        )
        assert bp.status_code == 200
        assert bp.json()["phase"] == "paid"
        assert bp.json()["committed_transaction"]["id"] == conf2["committed_transaction"]["id"]
        assert bp.json()["committed_transaction"]["payment_status"] == "paid"
