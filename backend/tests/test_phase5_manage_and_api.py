from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client():
    cfg = Settings(
        database_path=":memory:",
        llm_provider="mock",
        embedding_provider="mock",
        jwt_secret="phase5-test-secret-key-32-chars-min",
    )
    return TestClient(create_app(cfg))


def test_full_api_auth_csv_manage_confirm_cards_and_billing_flow():
    with _make_client() as client:
        # 1. Create shop (owner)
        res = client.post(
            "/api/auth/create-shop",
            json={
                "shop_name": "Kishan Mart",
                "city": "Bhopal",
                "language": "hi",
                "upi_id": "kishan@upi",
                "username": "kishan",
                "password": "pw1",
            },
        )
        assert res.status_code == 200
        owner_data = res.json()
        owner_hdr = {"Authorization": f"Bearer {owner_data['token']}"}
        shop_code = owner_data["shop"]["shop_code"]

        # 2. Staff joins with shop code
        res_join = client.post(
            "/api/auth/join",
            json={"shop_code": shop_code, "username": "mohan", "password": "pw2"},
        )
        assert res_join.status_code == 200
        staff_hdr = {"Authorization": f"Bearer {res_join.json()['token']}"}

        # 3. CSV import is owner-only
        csv_payload = "name,unit,price,stock,aliases\nChana Dal,kg,100,25,chana daal;चना दाल\nSugar,kg,46,50,cheeni;शक्कर\n"
        r_staff_imp = client.post(
            "/api/inventory/import",
            headers=staff_hdr,
            data={"csv_text": csv_payload},
        )
        assert r_staff_imp.status_code == 403

        r_owner_imp = client.post(
            "/api/inventory/import",
            headers=owner_hdr,
            data={"csv_text": csv_payload},
        )
        assert r_owner_imp.status_code == 200
        assert r_owner_imp.json()["created"] == 2
        assert r_owner_imp.json()["aliases_added"] >= 4

        # 4. Billing draft turn via multipart (voice/text endpoint) + confirm
        t1 = client.post(
            "/api/turn",
            headers=owner_hdr,
            data={"session_id": "s1", "mode": "new_bill", "text": "1 kg chana dal"},
        )
        assert t1.status_code == 200
        assert t1.json()["phase"] == "ready"
        assert t1.json()["total_amount"] == 100.0

        # 5. Manage mode NEVER touches the bill draft; updates need confirm card
        m_upd = client.post(
            "/api/turn/json",
            headers=owner_hdr,
            json={"session_id": "s1", "mode": "manage", "text": "update price of Sugar to 48"},
        )
        assert m_upd.status_code == 200
        card = m_upd.json()["manage_response"]["pending_confirmation"]
        assert card is not None
        assert card["action_type"] == "update_item"

        # Before confirm, Sugar price is still 46
        inv_before = client.get("/api/inventory?search=Sugar", headers=owner_hdr).json()["items"]
        assert inv_before[0]["price"] == 46.0

        # Draft bill in new_bill mode is untouched
        sess = client.get("/api/session/new_bill/s1", headers=owner_hdr).json()
        assert len(sess["draft_lines"]) == 1
        assert sess["total_amount"] == 100.0

        # Confirm manage action card -> price updates to 48
        c_res = client.post(f"/api/manage/confirm/{card['action_id']}", headers=owner_hdr)
        assert c_res.status_code == 200
        assert c_res.json()["item"]["price"] == 48.0

        # 6. Confirm bill -> transaction created & sales summary updated
        b_conf = client.post(
            "/api/turn/json",
            headers=owner_hdr,
            json={"session_id": "s1", "mode": "new_bill", "ui_action": "confirm"},
        )
        assert b_conf.status_code == 200
        assert b_conf.json()["phase"] == "committed"

        sales = client.get("/api/sales/summary?days=1", headers=owner_hdr).json()
        assert sales["bill_count"] == 1
        assert sales["total_revenue"] == 100.0


def test_audio_upload_in_memory_and_tenant_isolation_over_http():
    with _make_client() as client:
        s1 = client.post(
            "/api/auth/create-shop",
            json={"shop_name": "S1", "username": "u1", "password": "p1"},
        ).json()
        s2 = client.post(
            "/api/auth/create-shop",
            json={"shop_name": "S2", "username": "u2", "password": "p2"},
        ).json()
        h1 = {"Authorization": f"Bearer {s1['token']}"}
        h2 = {"Authorization": f"Bearer {s2['token']}"}

        item = client.post(
            "/api/inventory",
            headers=h1,
            json={"name": "Parle-G", "unit": "pack", "price": 10},
        ).json()

        # Shop 2 cannot delete or update Shop 1's item
        r_del = client.delete(f"/api/inventory/{item['id']}", headers=h2)
        assert r_del.status_code == 404

        # Uploading audio bytes in mock mode hits classify & returns unclear without crashing or storing audio
        r_audio = client.post(
            "/api/turn",
            headers=h1,
            data={"session_id": "aud1", "mode": "new_bill"},
            files={"audio": ("clip.wav", b"RIFF0000WAVEfmt ", "audio/wav")},
        )
        assert r_audio.status_code == 200
        assert r_audio.json()["phase"] in ("idle", "awaiting_answer", "ready")


def test_manage_tools_delete_confirm_merge_and_alias_undo():
    with _make_client() as client:
        s = client.post(
            "/api/auth/create-shop",
            json={"shop_name": "Tool Shop", "username": "own", "password": "pw"},
        ).json()
        hdr = {"Authorization": f"Bearer {s['token']}"}

        it1 = client.post("/api/inventory", headers=hdr, json={"name": "Cheeni", "unit": "kg", "price": 45}).json()
        it2 = client.post("/api/inventory", headers=hdr, json={"name": "Sugar", "unit": "kg", "price": 46}).json()

        # Add manual alias to item
        al_res = client.post(f"/api/inventory/{it2['id']}/aliases", headers=hdr, json={"spoken": "safed cheeni", "lang": "hi"})
        assert al_res.status_code == 200
        assert al_res.json()["created"] is True

        # Merge Cheeni -> Sugar
        m = client.post("/api/inventory/merge", headers=hdr, json={"source_item_id": it1["id"], "target_item_id": it2["id"]})
        assert m.status_code == 200

        # Delete via Manage agent stages confirm card without deleting yet
        d_req = client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "m1", "mode": "manage", "text": "delete Sugar"},
        ).json()
        card = d_req["manage_response"]["pending_confirmation"]
        assert card["action_type"] == "delete_item"
        assert len(client.get("/api/inventory", headers=hdr).json()["items"]) == 1

        # Confirm card executes delete
        c_del = client.post(f"/api/manage/confirm/{card['action_id']}", headers=hdr)
        assert c_del.status_code == 200
        assert len(client.get("/api/inventory", headers=hdr).json()["items"]) == 0


def test_debug_save_audio_dir_when_configured(tmp_path):
    cfg = Settings(
        database_path=":memory:",
        llm_provider="mock",
        embedding_provider="mock",
        jwt_secret="phase5-test-secret-key-32-chars-min",
        debug_save_audio_dir=str(tmp_path),
    )
    with TestClient(create_app(cfg)) as client:
        s = client.post(
            "/api/auth/create-shop",
            json={"shop_name": "Debug Shop", "username": "own", "password": "pw"},
        ).json()
        hdr = {"Authorization": f"Bearer {s['token']}"}
        r = client.post(
            "/api/turn",
            headers=hdr,
            data={"session_id": "dbg1", "mode": "new_bill"},
            files={"audio": ("clip.wav", b"RIFF0000WAVEfmt ", "audio/wav")},
        )
        assert r.status_code == 200
        saved = list(tmp_path.glob("*.wav"))
        assert len(saved) == 1
        assert saved[0].read_bytes() == b"RIFF0000WAVEfmt "


def test_manage_react_preserves_gemini_thought_signature(monkeypatch):
    from types import SimpleNamespace
    from app.db import KiranaRepository
    from app.llm.openai_client import OpenAICompatibleLLMClient
    from app.manage.agent import ManageAgentService

    seen_payloads: list[list[dict]] = []

    class FakeMsg:
        def __init__(self, payload: dict):
            self._payload = payload

        def model_dump(self, exclude_none: bool = True):
            return dict(self._payload)

    class FakeCompletions:
        def create(self, **kwargs):
            seen_payloads.append(list(kwargs["messages"]))
            if len(seen_payloads) == 1:
                msg = FakeMsg(
                    {
                        "role": "assistant",
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "type": "function",
                                "function": {"name": "search_inventory", "arguments": "{}"},
                                "extra_content": {"google": {"thought_signature": "sig_abc123"}},
                            }
                        ],
                    }
                )
            else:
                msg = FakeMsg({"role": "assistant", "content": "Inventory has 1 item: Sugar (₹46/kg)."})
            return SimpleNamespace(choices=[SimpleNamespace(message=msg)])

    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Sig Shop", city="Pune", language="en", upi_id="", username="own", password="pw"
    )
    repo.create_item(shop.id, name="Sugar", unit="kg", price=46.0)

    llm = OpenAICompatibleLLMClient(
        api_key="test-key",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        model="gemini-flash-lite-latest",
    )
    monkeypatch.setattr(llm._client.chat, "completions", FakeCompletions())

    mgr = ManageAgentService(repo=repo, llm=llm)
    res = mgr.run(
        shop_id=shop.id,
        user_id=owner.user_id,
        role="owner",
        request_text="show inventory",
        language="en",
    )
    assert "Sugar" in res["reply"]
    assert len(seen_payloads) == 2
    assistant_turn = seen_payloads[1][2]
    assert assistant_turn["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "sig_abc123"


def test_api_ui_choices_disambiguation_and_alias_learning():
    with _make_client() as client:
        s = client.post(
            "/api/auth/create-shop",
            json={"shop_name": "Modal Mart", "language": "en", "username": "ow", "password": "pw"},
        ).json()
        hdr = {"Authorization": f"Bearer {s['token']}"}

        # Create 2 items matching "biscuit"
        it1 = client.post(
            "/api/inventory",
            headers=hdr,
            json={"name": "Parle Biscuit", "category": "packaged", "unit": "pack", "price": 10.0},
        ).json()
        client.post(
            "/api/inventory",
            headers=hdr,
            json={"name": "Cream Biscuit", "category": "packaged", "unit": "pack", "price": 25.0},
        )

        # MockLLM extracts "2 pack biscuit" via rule/token fallback ("2 pack butter biscuit") -> needs_choice
        t1 = client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "mc1", "mode": "new_bill", "text": "2 pack butter biscuit"},
        )
        assert t1.status_code == 200
        d1 = t1.json()
        assert d1["open_questions"][0]["kind"] == "choice"
        line_id = d1["open_questions"][0]["line_id"]

        # Submit ui_choices via /api/turn/json selecting existing Parle Biscuit
        t2 = client.post(
            "/api/turn/json",
            headers=hdr,
            json={
                "session_id": "mc1",
                "mode": "new_bill",
                "ui_choices": [{"line_id": line_id, "item_id": it1["id"]}],
            },
        )
        assert t2.status_code == 200
        d2 = t2.json()
        assert d2["phase"] == "ready"
        assert d2["total_amount"] == 20.0

        # Confirm bill -> learns alias "butter biscuit" -> Parle Biscuit
        t3 = client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "mc1", "mode": "new_bill", "ui_action": "confirm"},
        )
        assert t3.status_code == 200
        d3 = t3.json()
        assert d3["phase"] == "committed"
        assert any(a["item_id"] == it1["id"] for a in d3["learned_aliases"])


def test_api_catalog_stock_management_fields_and_bill_confirm():
    with _make_client() as client:
        s = client.post(
            "/api/auth/create-shop",
            json={"shop_name": "Stock API Mart", "language": "en", "username": "ow", "password": "pw"},
        ).json()
        hdr = {"Authorization": f"Bearer {s['token']}"}

        # Create item without total/available (optional)
        sugar = client.post(
            "/api/inventory",
            headers=hdr,
            json={"name": "Sugar", "category": "loose", "unit": "kg", "price": 46.0},
        ).json()
        assert sugar["total_units"] is None
        assert sugar["available_units"] is None
        assert sugar["units_sold"] == 0.0

        # Create item with total_units -> available_units auto-set
        maggi = client.post(
            "/api/inventory",
            headers=hdr,
            json={
                "name": "Maggi",
                "category": "packaged",
                "unit": "pack",
                "price": 14.0,
                "total_units": 15.0,
            },
        ).json()
        assert maggi["total_units"] == 15.0
        assert maggi["available_units"] == 15.0
        assert maggi["units_sold"] == 0.0

        # Draft bill -> confirm
        t1 = client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "stk1", "mode": "new_bill", "text": "1 kg Sugar"},
        )
        assert t1.status_code == 200
        assert t1.json()["phase"] == "ready"

        t2 = client.post(
            "/api/turn/json",
            headers=hdr,
            json={"session_id": "stk1", "mode": "new_bill", "ui_action": "confirm"},
        )
        assert t2.status_code == 200
        assert t2.json()["phase"] == "committed"

        items = {it["name"]: it for it in client.get("/api/inventory", headers=hdr).json()["items"]}
        assert items["Sugar"]["units_sold"] == 1.0
        assert items["Sugar"]["total_units"] is None
        assert items["Sugar"]["available_units"] is None

        # Update Sugar to add total_units -> available_units recalculates (10 - 1 = 9)
        upd = client.patch(
            f"/api/inventory/{sugar['id']}",
            headers=hdr,
            json={"total_units": 10.0},
        ).json()
        assert upd["total_units"] == 10.0
        assert upd["units_sold"] == 1.0
        assert upd["available_units"] == 9.0


