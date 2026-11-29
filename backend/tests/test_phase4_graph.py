from __future__ import annotations

import pytest

from app.db import KiranaRepository
from app.embeddings import DeterministicHashEmbeddingProvider
from app.graph import BillingGraphService
from app.llm import MockLLMClient
from app.nlp import ItemResolver, normalise_text
from app.schemas import (
    ClassifiedAnswer,
    ClassifiedChoice,
    ClassifiedItem,
    ClassifyOutput,
)


def _make_service(llm: MockLLMClient | None = None):
    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Apna Kirana",
        city="Jaipur",
        language="hi",
        upi_id="apna@upi",
        username="owner",
        password="pw",
    )
    llm_client = llm or MockLLMClient()
    resolver = ItemResolver(DeterministicHashEmbeddingProvider())
    svc = BillingGraphService(repo=repo, llm=llm_client, resolver=resolver)
    return repo, shop, owner, llm_client, svc


def test_day1_and_day3_voice_billing_journey():
    repo, shop, owner, llm, svc = _make_service()

    # DAY 1: "1 kg chana dal" -> unknown -> asks rate -> "100 rupees" -> confirm -> saved
    t1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="day1",
        text="1 kg chana dal",
    )
    assert t1["phase"] == "awaiting_answer"
    assert len(t1["open_questions"]) == 1
    assert t1["open_questions"][0]["kind"] == "price"

    t2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="day1",
        text="100 rupees",
    )
    assert t2["phase"] == "ready"
    assert t2["total_amount"] == 100.0

    # UI Confirm bypasses LLM
    calls_before_confirm = len(llm.classify_calls)
    t3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="day1",
        ui_action="confirm",
    )
    assert len(llm.classify_calls) == calls_before_confirm
    assert t3["phase"] == "committed"
    assert t3["committed_transaction"]["total_amount"] == 100.0
    assert len(t3["learned_aliases"]) == 1
    assert len(repo.list_items(shop.id)) == 1

    # DAY 3 (fresh session): "1 kg chana dal" -> found -> ZERO questions -> confirm
    d3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="day3",
        text="1 kg chana dal",
    )
    assert d3["phase"] == "ready"
    assert d3["open_questions"] == []
    assert d3["total_amount"] == 100.0


def test_ambiguous_dal_choice_and_learning_new_alias_at_commit():
    repo, shop, owner, _, svc = _make_service()
    chana = repo.create_item(shop.id, name="Chana Dal", unit="kg", price=100.0)
    toor = repo.create_item(shop.id, name="Toor Dal", unit="kg", price=150.0)
    onion = repo.create_item(shop.id, name="Onion", unit="kg", price=40.0)
    repo.add_alias(shop.id, item_id=chana.id, spoken="चना दाल", transliterated="chana dal", folded=normalise_text("chana dal"))
    repo.add_alias(shop.id, item_id=toor.id, spoken="तूर दाल", transliterated="toor dal", folded=normalise_text("toor dal"))
    repo.add_alias(shop.id, item_id=onion.id, spoken="प्याज", transliterated="pyaz", folded=normalise_text("pyaz"))

    # Partial "dal" must ask "which one, or new item?"
    t1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="amb",
        text="1 kg dal",
    )
    assert t1["phase"] == "awaiting_answer"
    assert t1["open_questions"][0]["kind"] == "choice"
    assert len(t1["open_questions"][0]["candidates"]) == 2

    # User picks Toor Dal
    t2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="amb",
        text="toor dal",
    )
    assert t2["phase"] == "ready"
    assert t2["total_amount"] == 150.0

    # Also test learning an unmatched dialect alias ("kanda" -> mapped to Onion) at commit
    llm = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="1 kg kanda",
                language="mr",
                items=[ClassifiedItem(spoken="कांदा", transliterated="kanda", qty=1.0, unit="kg")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="Onion",
                language="mr",
                choices=[ClassifiedChoice(line_id="L1", item_id=onion.id)],
            ),
        ]
    )
    svc_learn = BillingGraphService(
        repo=repo,
        llm=llm,
        resolver=ItemResolver(DeterministicHashEmbeddingProvider()),
    )
    # Wait: "kanda" has no alias on Onion yet, so force choice via direct choice answer or candidate
    # Seed a fuzzy-close alias or verify needs_choice -> user maps -> learned at commit
    repo.add_alias(shop.id, item_id=onion.id, spoken="कांदाज", transliterated="kandaa", folded=normalise_text("kandaa"))
    # Wait: exact phonetic fold of kanda == kandaa! Let's use "kande" (fuzzy ~0.80) so it produces candidate!
    llm_learn = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="1 kg kande",
                language="mr",
                items=[ClassifiedItem(spoken="कांदे", transliterated="kande", qty=1.0, unit="kg")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="Onion",
                language="mr",
                choices=[ClassifiedChoice(line_id="L1", item_id=onion.id)],
            ),
        ]
    )
    svc2 = BillingGraphService(
        repo=repo,
        llm=llm_learn,
        resolver=ItemResolver(DeterministicHashEmbeddingProvider()),
    )
    l1 = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="lrn", text="1 kg kande")
    assert l1["open_questions"][0]["kind"] == "choice"
    l2 = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="lrn", text="Onion")
    assert l2["phase"] == "ready"
    l3 = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="lrn", ui_action="confirm")
    assert l3["phase"] == "committed"
    assert any(a["folded"] == normalise_text("kande") for a in l3["learned_aliases"])


def test_25_rupees_for_250g_unclear_basis_then_total():
    llm = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="250 g jeera",
                language="hi",
                items=[ClassifiedItem(spoken="जीरा", transliterated="jeera", qty=250.0, unit="g")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="25 rupees",
                language="hi",
                answers=[ClassifiedAnswer(line_id="L1", price=25.0, basis="unclear")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="total",
                language="hi",
                answers=[ClassifiedAnswer(line_id="L1", price=25.0, basis="total")],
            ),
        ]
    )
    repo, shop, owner, _, svc = _make_service(llm)

    r1 = svc.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="b1", text="250 g jeera")
    assert r1["open_questions"][0]["kind"] == "price"

    r2 = svc.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="b1", text="25 rupees")
    assert r2["phase"] == "awaiting_answer"
    assert r2["open_questions"][0]["kind"] == "basis"

    r3 = svc.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="b1", text="total")
    assert r3["phase"] == "ready"
    assert r3["total_amount"] == 25.0
    assert r3["draft_lines"][0]["unit_price"] == pytest.approx(25.0 / 250.0)


def test_edit_cancel_unclear_retry_and_confirm_blocked():
    repo, shop, owner, llm, svc = _make_service()
    sugar = repo.create_item(shop.id, name="Sugar", unit="kg", price=45.0)
    repo.add_alias(shop.id, item_id=sugar.id, spoken="चीनी", transliterated="cheeni", folded=normalise_text("cheeni"))

    # Add known + unknown item
    r1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ed",
        text="1 kg cheeni aur 1 pack masala_x",
    )
    assert r1["phase"] == "awaiting_answer"

    # UI Confirm is blocked while masala_x is open
    blocked = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ed",
        ui_action="confirm",
    )
    assert blocked["phase"] == "awaiting_answer"

    # Edit qty of cheeni to 2
    r_edit = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ed",
        text="change qty of cheeni to 2",
    )
    assert r_edit["draft_lines"][0]["qty"] == 2.0
    assert r_edit["draft_lines"][0]["line_total"] == 90.0

    # Unclear input triggers validator retry & downgrade to unclear
    llm.push_response(ClassifyOutput(intent="new_bill", transcript="bad", items=[]))
    llm.push_response(ClassifyOutput(intent="new_bill", transcript="still bad", items=[]))
    r_unclear = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ed",
        text="...",
    )
    assert "समझ" in r_unclear["reply"] or "repeat" in r_unclear["reply"].lower()

    # UI Cancel bypasses LLM and clears draft
    r_cancel = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ed",
        ui_action="cancel",
    )
    assert r_cancel["phase"] == "cancelled"
    assert r_cancel["draft_lines"] == []


def test_max_two_asks_then_one_off_fallback():
    llm = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="1 pack special mithai",
                language="en",
                items=[ClassifiedItem(spoken="special mithai", transliterated="special mithai", qty=1.0, unit="pack")],
            ),
            ClassifyOutput(intent="unclear", transcript="hmm", language="en"),
            ClassifyOutput(
                intent="answer",
                transcript="200",
                language="en",
                answers=[ClassifiedAnswer(line_id="L1", price=200.0, basis="per_unit")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="150",
                language="en",
                answers=[ClassifiedAnswer(line_id="L1", price=150.0, basis="per_unit")],
            ),
        ]
    )
    repo, shop, owner, _, svc = _make_service(llm)

    # Ask 1
    t1 = svc.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="mx", text="1 pack special mithai")
    assert t1["open_questions"][0]["kind"] == "price"
    assert t1["draft_lines"][0]["asks_count"] == 1

    # Simulate another unresolved round where line still needs basis -> Ask 2
    # Force basis unclear for ask 2
    llm2 = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="2 pack special mithai",
                language="en",
                items=[ClassifiedItem(spoken="special mithai", transliterated="special mithai", qty=2.0, unit="pack")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="100",
                language="en",
                answers=[ClassifiedAnswer(line_id="L1", price=100.0, basis="unclear")],
            ),
            ClassifyOutput(
                intent="edit",
                transcript="change qty to 3",
                language="en",
                edits=[{"line_id": "L1", "op": "set_qty", "value": 3.0}],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="120",
                language="en",
                answers=[ClassifiedAnswer(line_id="L1", price=120.0, basis="per_unit")],
            ),
        ]
    )
    svc2 = BillingGraphService(repo=repo, llm=llm2, resolver=ItemResolver(DeterministicHashEmbeddingProvider()))
    a1 = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="mx2", text="2 pack special mithai")
    assert a1["draft_lines"][0]["asks_count"] == 1
    a2 = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="mx2", text="100")
    assert a2["draft_lines"][0]["asks_count"] == 2
    a3 = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="mx2", text="change qty to 3")
    assert a3["open_questions"][0]["kind"] == "confirm_fallback"
    a4 = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="mx2", text="120")
    assert a4["phase"] == "ready"
    assert a4["draft_lines"][0]["is_one_off"] is True

    # Confirming one-off line does NOT add it to shop catalog
    items_before = len(repo.list_items(shop.id))
    c = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="mx2", ui_action="confirm")
    assert c["phase"] == "committed"
    assert len(repo.list_items(shop.id)) == items_before


def test_edit_price_in_resolved_bill_asks_inventory_sync_and_updates_both_on_confirm():
    repo, shop, owner, _, svc = _make_service()
    dal = repo.create_item(shop.id, name="Chana Dal", unit="kg", price=100.0)
    repo.add_alias(
        shop.id,
        item_id=dal.id,
        spoken="चना दाल",
        transliterated="chana dal",
        folded=normalise_text("chana dal"),
    )

    # 1. Start resolved bill: 2 kg Chana Dal = 200
    r1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="psync1",
        text="2 kg chana dal",
    )
    assert r1["phase"] == "ready"
    assert r1["total_amount"] == 200.0

    # 2. Edit price to 120 -> asks whether to update inventory too; bill confirm blocked until answered
    r2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="psync1",
        text="change price of chana dal to 120",
    )
    assert r2["phase"] == "awaiting_answer"
    assert r2["open_questions"][0]["kind"] == "inventory_price_sync"
    # Inventory price not yet mutated before confirmation
    assert repo.get_item(shop.id, dal.id).price == 100.0

    # 3. User confirms updating inventory -> updates BOTH inventory (+ price_history) and bill
    r3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="psync1",
        text="update inventory",
    )
    assert r3["phase"] == "ready"
    assert r3["draft_lines"][0]["unit_price"] == 120.0
    assert r3["total_amount"] == 240.0
    assert repo.get_item(shop.id, dal.id).price == 120.0
    hist = repo.get_price_history(shop.id, dal.id)
    assert hist[0]["new_price"] == 120.0
    assert hist[0]["source"] == "bill_edit"

    # 4. Edit price again to 115, but choose "only this bill" -> updates ONLY bill, not inventory
    r4 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="psync1",
        text="change price of chana dal to 115",
    )
    assert r4["open_questions"][0]["kind"] == "inventory_price_sync"

    r5 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="psync1",
        text="only this bill",
    )
    assert r5["phase"] == "ready"
    assert r5["total_amount"] == 230.0
    assert repo.get_item(shop.id, dal.id).price == 120.0


def test_item_categories_loose_packaged_and_counted_billing_rules():
    repo, shop, owner, _, svc = _make_service()

    # 1. Loose item (Chana Dal): decimal quantities + weight conversion (250 g of ₹100/kg = ₹25)
    dal = repo.create_item(
        shop.id, name="Chana Dal", category="loose", unit="kg", price=100.0
    )
    repo.add_alias(
        shop.id, item_id=dal.id, spoken="chana dal", transliterated="chana dal", folded=normalise_text("chana dal")
    )

    # 2. Packaged SKUs (Maggi 70g vs Maggi 140g): separate SKUs, whole packs only
    m70 = repo.create_item(
        shop.id, name="Maggi 70g", category="packaged", pack_size="70g", unit="pack", price=14.0
    )
    m140 = repo.create_item(
        shop.id, name="Maggi 140g", category="packaged", pack_size="140g", unit="pack", price=28.0
    )
    repo.add_alias(
        shop.id, item_id=m70.id, spoken="maggi 70g", transliterated="maggi 70g", folded=normalise_text("maggi 70g")
    )
    repo.add_alias(
        shop.id, item_id=m140.id, spoken="maggi 140g", transliterated="maggi 140g", folded=normalise_text("maggi 140g")
    )

    # 3. Counted item (Eggs): whole count or pcs <-> dozen (6 pcs of ₹72/dozen = ₹36)
    eggs = repo.create_item(
        shop.id, name="Eggs", category="counted", unit="dozen", price=72.0
    )
    repo.add_alias(
        shop.id, item_id=eggs.id, spoken="eggs", transliterated="eggs", folded=normalise_text("eggs")
    )

    # Loose decimal + counted whole pcs + packaged whole pack
    b1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="cat1",
        text="250 g chana dal aur 2 pack maggi 70g aur 6 pcs eggs",
    )
    assert b1["phase"] == "ready"
    assert b1["draft_lines"][0]["line_total"] == 25.0
    assert b1["draft_lines"][1]["line_total"] == 28.0
    assert b1["draft_lines"][2]["line_total"] == 36.0
    assert b1["total_amount"] == 89.0

    # Fractional qty on packaged item triggers whole_qty question, resolved when whole number given
    b2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="cat2",
        text="aadha pack maggi 140g",
    )
    assert b2["phase"] == "awaiting_answer"
    assert b2["open_questions"][0]["kind"] == "whole_qty"

    b3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="cat2",
        text="2",
    )
    assert b3["phase"] == "ready"
    assert b3["draft_lines"][0]["qty"] == 2.0
    assert b3["total_amount"] == 56.0


def test_choice_line_answered_directly_with_price_learns_new_item_and_2step_basis_does_not_become_one_off():
    repo, shop, owner, _, svc = _make_service()
    # Seed Milk Packet so "Parle-G" gets a candidate (needs_choice), then user answers with price directly
    milk = repo.create_item(shop.id, name="Milk Packet", category="packaged", unit="pack", price=20.0)
    repo.add_alias(shop.id, item_id=milk.id, spoken="milk packet", transliterated="milk packet", folded=normalise_text("milk packet"))

    llm = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="2 pack Parle-G",
                language="en",
                items=[ClassifiedItem(spoken="Parle-G", transliterated="Parle-G", english="Parle-G", category="packaged", qty=2.0, unit="pack")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="10",
                language="en",
                answers=[ClassifiedAnswer(line_id="L1", price=10.0, basis="per_unit")],
            ),
        ]
    )
    svc_c = BillingGraphService(repo=repo, llm=llm, resolver=ItemResolver(DeterministicHashEmbeddingProvider()))
    # Force needs_choice by adding a close-ish alias or checking direct price answer on any choice line:
    # Even simpler: verify via 2-step price -> basis ("250 g jeera" -> "25" -> "total") saves as new catalog item, NOT one-off!
    t1 = svc.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="nlearn1", text="250 g jeera")
    assert t1["open_questions"][0]["kind"] == "price"
    # Answer with unclear basis (2nd ask)
    llm2 = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="250 g jeera",
                language="en",
                items=[ClassifiedItem(spoken="jeera", transliterated="jeera", category="loose", qty=250.0, unit="g")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="25",
                language="en",
                answers=[ClassifiedAnswer(line_id="L1", price=25.0, basis="unclear")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="total",
                language="en",
                answers=[ClassifiedAnswer(line_id="L1", price=25.0, basis="total")],
            ),
        ]
    )
    svc2 = BillingGraphService(repo=repo, llm=llm2, resolver=ItemResolver(DeterministicHashEmbeddingProvider()))
    svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="nlearn2", text="250 g jeera")
    svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="nlearn2", text="25")
    r3 = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="nlearn2", text="total")
    assert r3["phase"] == "ready"
    assert r3["draft_lines"][0]["is_one_off"] is False
    c = svc2.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="nlearn2", ui_action="confirm")
    assert c["phase"] == "committed"
    # Jeera MUST be learned and saved in shop inventory!
    assert any(it.name.lower() == "jeera" for it in repo.list_items(shop.id))

    # Also test answering a needs_choice line directly with a price (bypassing choice) saves it as new item
    bisc = repo.create_item(shop.id, name="Glucose Biscuit", category="packaged", unit="pack", price=15.0)
    repo.add_alias(shop.id, item_id=bisc.id, spoken="parle biscuit", transliterated="parle biscuit", folded=normalise_text("parle biscuit"))
    repo.add_alias(shop.id, item_id=milk.id, spoken="parle milk", transliterated="parle milk", folded=normalise_text("parle milk"))
    llm3 = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="2 pack Parle-G Gold",
                language="en",
                items=[ClassifiedItem(spoken="Parle-G Gold", transliterated="Parle-G Gold", english="Parle-G Gold", category="packaged", qty=2.0, unit="pack")],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="10",
                language="en",
                answers=[ClassifiedAnswer(line_id="L1", price=10.0, basis="per_unit")],
            ),
        ]
    )
    svc3 = BillingGraphService(repo=repo, llm=llm3, resolver=ItemResolver(DeterministicHashEmbeddingProvider()))
    q1 = svc3.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="nlearn3", text="2 pack Parle-G Gold")
    assert q1["open_questions"][0]["kind"] == "choice"
    q2 = svc3.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="nlearn3", text="10")
    assert q2["phase"] == "ready"
    c3 = svc3.run_turn(shop_id=shop.id, user_id=owner.user_id, shop_code=shop.shop_code, session_id="nlearn3", ui_action="confirm")
    assert c3["phase"] == "committed"
    assert any(it.name == "Parle-G Gold" and it.price == 10.0 for it in repo.list_items(shop.id))


def test_multi_item_needs_choice_modal_ui_choices_and_mixed_resolution():
    repo = KiranaRepository(":memory:")
    shop, owner = repo.create_shop(
        shop_name="Choice Mart", city="Pune", language="en", upi_id="choice@upi", username="o", password="p"
    )
    # 2 candidates matching "mirch" prefix/word
    mirch_red = repo.create_item(shop.id, name="Red Mirch", category="loose", unit="kg", price=200.0)
    mirch_green = repo.create_item(shop.id, name="Green Mirch", category="loose", unit="kg", price=80.0)
    repo.add_alias(shop.id, item_id=mirch_red.id, spoken="lal mirch", transliterated="lal mirch", folded=normalise_text("lal mirch"))
    repo.add_alias(shop.id, item_id=mirch_green.id, spoken="hari mirch", transliterated="hari mirch", folded=normalise_text("hari mirch"))

    # 3 candidates matching "biscuit" prefix/word
    b1 = repo.create_item(shop.id, name="Marie Biscuit", category="packaged", unit="pack", price=10.0)
    b2 = repo.create_item(shop.id, name="Good Day Biscuit", category="packaged", unit="pack", price=20.0)
    b3 = repo.create_item(shop.id, name="Oreo Biscuit", category="packaged", unit="pack", price=30.0)

    llm = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="500 g mirch and 2 pack biscuit",
                language="en",
                items=[
                    ClassifiedItem(spoken="kashmiri mirch", transliterated="kashmiri mirch", category="loose", qty=500.0, unit="g"),
                    ClassifiedItem(spoken="cracker biscuit", transliterated="cracker biscuit", category="packaged", qty=2.0, unit="pack"),
                ],
            ),
            # Reply after second item enters needs_price flow
            ClassifyOutput(
                intent="answer",
                transcript="15",
                language="en",
                answers=[ClassifiedAnswer(line_id="L2", price=15.0, basis="per_unit")],
            ),
        ]
    )
    svc = BillingGraphService(repo=repo, llm=llm, resolver=ItemResolver(DeterministicHashEmbeddingProvider()))

    # 1. Initial turn produces 2 structured choice questions, WITHOUT dumping options into reply text
    t1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ui_choice_1",
        text="500 g kashmiri mirch and 2 pack cracker biscuit",
    )
    assert t1["phase"] == "awaiting_answer"
    choices_qs = [q for q in t1["open_questions"] if q["kind"] == "choice"]
    assert len(choices_qs) == 2
    assert len(choices_qs[0]["candidates"]) == 2
    assert len(choices_qs[1]["candidates"]) == 3
    assert "Red Mirch" not in t1["reply"]
    assert "Marie Biscuit" not in t1["reply"]
    assert "kashmiri mirch" in t1["reply"]
    assert "cracker biscuit" in t1["reply"]

    # 2. User resolves via ChoiceResolutionModal: L1 -> Red Mirch (existing), L2 -> + New Item (None)
    t2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ui_choice_1",
        ui_choices=[
            {"line_id": "L1", "item_id": mirch_red.id},
            {"line_id": "L2", "item_id": None},
        ],
    )
    assert t2["phase"] == "awaiting_answer"
    # L1 resolved (500g * 200/kg = 100.0) and bill updated; L2 asks for price as new item
    assert t2["total_amount"] == 100.0
    assert len(t2["open_questions"]) == 1
    assert t2["open_questions"][0]["kind"] == "price"
    assert t2["open_questions"][0]["line_id"] == "L2"

    # 3. User gives price for new item L2 -> bill becomes ready with updated total (100 + 2*15 = 130)
    t3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ui_choice_1",
        text="15",
    )
    assert t3["phase"] == "ready"
    assert t3["total_amount"] == 130.0

    # 4. Confirm bill -> alias learned for mirch_red AND new item created in inventory for cracker biscuit
    t4 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="ui_choice_1",
        ui_action="confirm",
    )
    assert t4["phase"] == "committed"
    assert any(
        a["transliterated"] == "kashmiri mirch" and a["item_id"] == mirch_red.id
        for a in t4["learned_aliases"]
    )
    assert any(it.name == "Cracker Biscuit" and it.price == 15.0 for it in repo.list_items(shop.id))
    assert b1.id and b2.id and b3.id


def test_classify_context_top_items_include_aliases():
    repo, shop, owner, llm, svc = _make_service()
    dal = repo.create_item(shop.id, name="Chana Dal", unit="kg", price=100.0)
    sugar = repo.create_item(shop.id, name="Sugar", unit="kg", price=45.0)
    repo.add_alias(
        shop.id,
        item_id=dal.id,
        spoken="चना दाल",
        transliterated="chana daal",
        folded=normalise_text("chana daal"),
    )
    repo.add_alias(
        shop.id,
        item_id=dal.id,
        spoken="Chana Dal",
        transliterated="chana dal",
        folded=normalise_text("chana dal"),
    )
    repo.add_alias(
        shop.id,
        item_id=sugar.id,
        spoken="चीनी",
        transliterated="cheeni",
        folded=normalise_text("cheeni"),
    )

    svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="top_aliases",
        text="1 kg chana dal",
    )

    assert len(llm.classify_calls) == 1
    top_items = llm.classify_calls[0].context.top_items
    by_id = {item["id"]: item for item in top_items}
    assert dal.id in by_id and sugar.id in by_id
    assert by_id[dal.id]["aliases"] == ["चना दाल", "chana daal"]
    assert by_id[sugar.id]["aliases"] == ["चीनी", "cheeni"]


def test_classify_context_includes_pack_size_in_top_items_and_candidates():
    repo, shop, owner, llm, svc = _make_service()
    p250 = repo.create_item(
        shop.id, name="Aachi Masala 250g", category="packaged", pack_size="250g", unit="pack", price=50.0
    )
    p500 = repo.create_item(
        shop.id, name="Aachi Masala 500g", category="packaged", pack_size="500g", unit="pack", price=95.0
    )
    for it in (p250, p500):
        repo.add_alias(
            shop.id,
            item_id=it.id,
            spoken=it.name,
            transliterated=it.name,
            folded=normalise_text(it.name),
        )

    # First turn: ambiguous pack size -> returns needs_choice with pack_size on candidates
    t1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="pack_ctx",
        text="1 pack aachi masala",
    )
    assert t1["phase"] == "awaiting_answer"
    assert t1["open_questions"][0]["kind"] == "choice"
    assert {c["pack_size"] for c in t1["open_questions"][0]["candidates"]} == {"250g", "500g"}

    # top_items in Turn 1 classify context carried pack_size
    top_by_id = {it["id"]: it for it in llm.classify_calls[0].context.top_items}
    assert top_by_id[p250.id]["pack_size"] == "250g"
    assert top_by_id[p500.id]["pack_size"] == "500g"

    # Second turn: user picks "500g" -> Turn 2 classify context open_questions.candidates includes pack_size
    t2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="pack_ctx",
        text="500g",
    )
    oq_cands = llm.classify_calls[1].context.open_questions[0].candidates
    assert {c["pack_size"] for c in oq_cands} == {"250g", "500g"}
    assert t2["phase"] == "ready"
    assert t2["draft_lines"][0]["item_id"] == p500.id
    assert t2["draft_lines"][0]["pack_size"] == "500g"
    assert t2["total_amount"] == 95.0


def test_new_pack_size_sku_does_not_collide_with_existing_base_name_sku():
    scripted = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="Aachi Masala chinna packet 250 grams onnu",
                language="ta",
                items=[
                    ClassifiedItem(
                        spoken="ஆச்சி மசாலா சின்ன பாக்கெட் 250கிராம் ஒன்று",
                        transliterated="Aachi Masala 250g packet",
                        english="Aachi Masala",
                        category="packaged",
                        pack_size="250g",
                        qty=1.0,
                        unit="pack",
                    )
                ],
            ),
            ClassifyOutput(
                intent="answer",
                transcript="20",
                language="ta",
                answers=[ClassifiedAnswer(line_id="L1", price=20.0, basis="per_unit")],
            ),
        ]
    )
    repo, shop, owner, _, svc = _make_service(llm=scripted)
    # Existing item has base name "Aachi Masala" with pack_size="500g"
    sku_500 = repo.create_item(
        shop.id,
        name="Aachi Masala",
        category="packaged",
        pack_size="500g",
        unit="pack",
        price=60.0,
    )

    # 1. Turn 1: pack_size mismatch surfaces 500g candidate with option to add new item
    t1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="new_pack_sku",
        text="Aachi Masala 250g",
    )
    assert t1["phase"] == "awaiting_answer"
    assert t1["open_questions"][0]["kind"] == "choice"

    # 2. User selects "new item"
    t2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="new_pack_sku",
        ui_choices=[{"line_id": "L1", "item_id": None}],
    )
    assert t2["phase"] == "awaiting_answer"
    assert t2["open_questions"][0]["kind"] == "price"

    # 3. User supplies price 20 -> item_name includes pack_size ("Aachi Masala 250g")
    t3 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="new_pack_sku",
        text="20",
    )
    assert t3["phase"] == "ready"
    assert t3["draft_lines"][0]["item_name"] == "Aachi Masala 250g"

    # 4. Confirm -> creates a brand-new 250g SKU instead of attaching to sku_500
    t4 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="new_pack_sku",
        ui_action="confirm",
    )
    assert t4["phase"] == "committed"
    all_items = repo.list_items(shop.id)
    assert len(all_items) == 2
    created = next(it for it in all_items if it.id != sku_500.id)
    assert created.name == "Aachi Masala 250g"
    assert created.pack_size == "250g"
    assert created.price == 20.0
    assert any(a["item_id"] == created.id for a in t4["learned_aliases"])


def test_units_sold_updates_only_after_bill_confirmation():
    llm = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="500 g sugar and 2 pack maggi and 1 kg rice",
                language="en",
                items=[
                    ClassifiedItem(spoken="sugar", transliterated="sugar", category="loose", qty=500.0, unit="g"),
                    ClassifiedItem(spoken="maggi", transliterated="maggi", category="packaged", qty=2.0, unit="pack"),
                    ClassifiedItem(spoken="rice", transliterated="rice", category="loose", qty=1.0, unit="kg", inline_price=65.0, inline_price_basis="per_unit"),
                ],
            ),
        ]
    )
    repo, shop, owner, _, svc = _make_service(llm=llm)
    sugar = repo.create_item(shop.id, name="Sugar", category="loose", unit="kg", price=48.0)
    maggi = repo.create_item(
        shop.id, name="Maggi", category="packaged", unit="pack", price=14.0, total_units=30.0
    )

    # 1. Draft is ready, NOT yet confirmed -> units_sold must still be 0
    t1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="stock_confirm",
        text="500 g sugar and 2 pack maggi and 1 kg rice at 65",
    )
    assert t1["phase"] == "ready"
    assert repo.get_item(shop.id, sugar.id).units_sold == 0.0
    assert repo.get_item(shop.id, maggi.id).units_sold == 0.0
    assert repo.get_item(shop.id, maggi.id).available_units == 30.0

    # 2. Confirm bill -> units_sold updates in item's unit (kg / pack), available updates if tracked
    t2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="stock_confirm",
        ui_action="confirm",
    )
    assert t2["phase"] == "committed"

    sugar_after = repo.get_item(shop.id, sugar.id)
    assert sugar_after.units_sold == 0.5
    assert sugar_after.total_units is None
    assert sugar_after.available_units is None

    maggi_after = repo.get_item(shop.id, maggi.id)
    assert maggi_after.units_sold == 2.0
    assert maggi_after.total_units == 30.0
    assert maggi_after.available_units == 28.0

    rice = next(it for it in repo.list_items(shop.id) if it.name == "Rice")
    assert rice.units_sold == 1.0
    assert rice.total_units is None
    assert rice.available_units is None


def test_classify_and_commit_enforce_latin_transliteration():
    # Even if LLM slips and returns Indic script in transliterated, ClassifiedItem & commit normalise it to Latin
    item = ClassifiedItem(
        spoken="गुड़",
        transliterated="गुड़",
        category="loose",
        qty=1.0,
        unit="kg",
        inline_price=60.0,
        inline_price_basis="per_unit",
    )
    assert item.spoken == "गुड़"
    assert item.transliterated.isascii()
    assert item.transliterated == "gud"

    llm = MockLLMClient(
        scripted=[
            ClassifyOutput(
                intent="new_bill",
                transcript="1 kg गुड़ 60",
                language="hi",
                items=[item],
            )
        ]
    )
    repo, shop, owner, _, svc = _make_service(llm=llm)
    t1 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="latin_enforce",
        text="1 kg gud 60",
    )
    assert t1["phase"] == "ready"
    t2 = svc.run_turn(
        shop_id=shop.id,
        user_id=owner.user_id,
        shop_code=shop.shop_code,
        session_id="latin_enforce",
        ui_action="confirm",
    )
    assert t2["phase"] == "committed"
    assert len(t2["learned_aliases"]) == 1
    assert t2["learned_aliases"][0]["spoken"] == "गुड़"
    assert t2["learned_aliases"][0]["transliterated"] == "gud"
    assert t2["learned_aliases"][0]["transliterated"].isascii()
    created = repo.list_items(shop.id)
    assert len(created) == 1
    assert created[0].name == "Gud"


