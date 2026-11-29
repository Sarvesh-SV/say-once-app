from __future__ import annotations

from rapidfuzz import fuzz
import pytest

from app.db import KiranaRepository
from app.embeddings import DeterministicHashEmbeddingProvider
from app.nlp import (
    KIRANA_SEED_CATALOG,
    ItemResolver,
    convert_quantity,
    count_seed_synonyms,
    is_partial_word,
    normalise_text,
    parse_indian_quantity,
)


def test_seed_catalog_has_at_least_300_synonyms():
    assert count_seed_synonyms() >= 300


def test_normaliser_indic_phonetic_folding_fillers_and_schwa():
    # Indic -> Latin + phonetic fold + schwa drop
    assert normalise_text("चना दाल") == normalise_text("chana daal")
    assert normalise_text("शक्कर") == normalise_text("shakkar")
    assert normalise_text("चावल") == normalise_text("chawal")
    # Fillers ("का"/"ka") dropped in both Indic and Latin
    assert "ka" not in normalise_text("सरसों का तेल", keep_spaces=True).split()
    assert fuzz.ratio(normalise_text("सरसों का तेल"), normalise_text("sarson ka tel")) >= 90
    # Fillers dropped & repeats collapsed
    assert normalise_text("ek packet parle g bhaiya dena") == normalise_text("parle g")


def test_indian_quantity_parsing_and_unit_conversion():
    assert parse_indian_quantity("aadha") == 0.5
    assert parse_indian_quantity("paav") == 0.25
    assert parse_indian_quantity("dedh") == 1.5
    assert parse_indian_quantity("dhai") == 2.5
    assert parse_indian_quantity("1/4") == 0.25
    assert convert_quantity(250, "g", "kg") == pytest.approx(0.25)
    assert convert_quantity(500, "ml", "l") == pytest.approx(0.5)
    assert convert_quantity(1, "kg", "l") is None


def test_partial_name_always_requests_confirmation():
    repo = KiranaRepository(":memory:")
    shop, _ = repo.create_shop(
        shop_name="Test Kirana", city="Jaipur", language="hi", upi_id="", username="u", password="p"
    )
    chana = repo.create_item(shop.id, name="Chana Dal", unit="kg", price=100.0)
    toor = repo.create_item(shop.id, name="Toor Dal", unit="kg", price=150.0)
    repo.add_alias(shop.id, item_id=chana.id, spoken="चना दाल", transliterated="chana dal", folded=normalise_text("chana dal"))
    repo.add_alias(shop.id, item_id=toor.id, spoken="तूर दाल", transliterated="toor dal", folded=normalise_text("toor dal"))

    assert is_partial_word("dal") is True
    assert is_partial_word("दाल") is True

    resolver = ItemResolver(DeterministicHashEmbeddingProvider())
    res = resolver.resolve(
        spoken="दाल",
        transliterated="dal",
        english=None,
        items=repo.list_items(shop.id),
        aliases=repo.list_aliases(shop.id),
    )
    assert res.status == "needs_choice"
    assert len(res.candidates) == 2


def test_embeddings_never_resolve_alone():
    repo = KiranaRepository(":memory:")
    shop, _ = repo.create_shop(
        shop_name="Emb Shop", city="Pune", language="hi", upi_id="", username="u", password="p"
    )
    sugar = repo.create_item(shop.id, name="Sugar", unit="kg", price=45.0)
    repo.add_alias(shop.id, item_id=sugar.id, spoken="चीनी", transliterated="cheeni", folded=normalise_text("cheeni"))

    resolver = ItemResolver(DeterministicHashEmbeddingProvider())
    # Completely different fuzzy word should not resolve via embeddings alone
    res = resolver.resolve(
        spoken="चीनी जैसा मीठा",
        transliterated="xyz unknown sweet",
        english=None,
        items=repo.list_items(shop.id),
        aliases=repo.list_aliases(shop.id),
    )
    assert res.status != "matched"


def test_resolver_benchmark_at_least_50_pairs():
    """Benchmark >= 50 spoken/transliterated pairs against seeded shop catalog.
    Reports accuracy and confidently-wrong rate.
    """
    repo = KiranaRepository(":memory:")
    shop, _ = repo.create_shop(
        shop_name="Bench Kirana", city="Indore", language="hi", upi_id="", username="u", password="p"
    )
    # Seed full catalog with Hindi/English aliases
    name_to_id: dict[str, int] = {}
    for canonical, unit, aliases in KIRANA_SEED_CATALOG:
        it = repo.create_item(shop.id, name=canonical, unit=unit, price=50.0)
        name_to_id[canonical] = it.id
        for spoken, trans, lang in aliases:
            repo.add_alias(
                shop.id,
                item_id=it.id,
                spoken=spoken,
                transliterated=trans,
                folded=normalise_text(trans),
                lang=lang,
                source="seed",
            )

    items = repo.list_items(shop.id)
    aliases = repo.list_aliases(shop.id)
    resolver = ItemResolver(DeterministicHashEmbeddingProvider())

    # 55 test pairs: phonetic variants, typos, Devanagari, English, plus 5 negative/unknown items
    test_cases: list[tuple[str, str, str | None, str | None]] = [
        ("चना दाल", "chana daal", None, "Chana Dal"),
        ("चणा डाल", "chana dal", None, "Chana Dal"),
        ("अरहर दाल", "arhar daal", None, "Toor Dal"),
        ("तुवर दाल", "tuwar dal", None, "Toor Dal"),
        ("मूंग दाल", "mung daal", None, "Moong Dal"),
        ("मसूर दाल", "masur dal", None, "Masoor Dal"),
        ("उड़द दाल", "urad daal", None, "Urad Dal"),
        ("राजमा", "raajma", None, "Rajma"),
        ("काबुली चना", "kabuli chana", None, "Kabuli Chana"),
        ("काला चना", "kaala chana", None, "Kala Chana"),
        ("चीनी", "cheenee", None, "Sugar"),
        ("शक्कर", "shakar", None, "Sugar"),
        ("गुड़", "gud", None, "Jaggery"),
        ("आटा", "aata", None, "Wheat Flour"),
        ("गेहूं का आटा", "gehu ka aata", None, "Wheat Flour"),
        ("बासमती चावल", "baasmati chawal", None, "Basmati Rice"),
        ("परमल चावल", "parmal chaval", None, "Regular Rice"),
        ("पोहा", "pohaa", None, "Poha"),
        ("सूजी", "soojee", None, "Suji"),
        ("रवा", "rawa", None, "Suji"),
        ("बेसन", "besan", None, "Besan"),
        ("मैदा", "maidaa", None, "Maida"),
        ("सरसों का तेल", "sarson ka tel", None, "Mustard Oil"),
        ("कड़वा तेल", "kadwa tel", None, "Mustard Oil"),
        ("फॉर्च्यून तेल", "fortune oil", None, "Refined Oil"),
        ("मूंगफली का तेल", "moongfali ka tel", None, "Groundnut Oil"),
        ("नारियल का तेल", "nariyal ka tel", None, "Coconut Oil"),
        ("देसी घी", "desee ghee", None, "Ghee"),
        ("नमक", "namak", None, "Salt"),
        ("टाटा नमक", "tata salt", None, "Salt"),
        ("काला नमक", "kala namak", None, "Black Salt"),
        ("हल्दी", "haldee", None, "Turmeric Powder"),
        ("लाल मिर्च", "laal mirch", None, "Red Chilli Powder"),
        ("धनिया पाउडर", "dhaniya powder", None, "Coriander Powder"),
        ("जीरा", "jeeraa", None, "Cumin Seeds"),
        ("राई", "rai", None, "Mustard Seeds"),
        ("गरम मसाला", "garam masala", None, "Garam Masala"),
        ("काली मिर्च", "kali mirch", None, "Black Pepper"),
        ("इलायची", "elaichee", None, "Cardamom"),
        ("लौंग", "laung", None, "Cloves"),
        ("हींग", "heeng", None, "Asafoetida"),
        ("चाय पत्ती", "chai patti", None, "Tea Leaves"),
        ("कॉफी", "coffee", None, "Coffee"),
        ("दूध", "doodh", None, "Milk"),
        ("दही", "dahee", None, "Curd"),
        ("पनीर", "paneer", None, "Paneer"),
        ("मक्खन", "makhan", None, "Butter"),
        ("डबल रोटी", "double roti", None, "Bread"),
        ("अंडे", "ande", None, "Eggs"),
        ("पार्ले जी", "parle g", None, "Parle-G"),
        ("मैगी", "maggi", "Maggi", "Maggi"),
        # Unknown items (expected: NOT matched to wrong item)
        ("ड्रैगन फ्रूट", "dragon fruit", None, None),
        ("एवोकाडो", "avocado", None, None),
        ("क्विनोआ", "quinoa", None, None),
        ("ब्रोकली", "broccoli", None, None),
    ]
    assert len(test_cases) >= 50

    correct = 0
    confidently_wrong = 0
    for spoken, trans, eng, expected_name in test_cases:
        res = resolver.resolve(
            spoken=spoken,
            transliterated=trans,
            english=eng,
            items=items,
            aliases=aliases,
        )
        if expected_name is None:
            if res.status == "matched":
                confidently_wrong += 1
            else:
                correct += 1
        else:
            if res.status == "matched" and res.item and res.item.name == expected_name:
                correct += 1
            elif res.status == "matched" and res.item and res.item.name != expected_name:
                confidently_wrong += 1

    accuracy = correct / len(test_cases)
    wrong_rate = confidently_wrong / len(test_cases)
    print(f"\nResolver benchmark: {correct}/{len(test_cases)} ({accuracy:.1%}), confidently_wrong={wrong_rate:.1%}")
    assert accuracy >= 0.92
    assert wrong_rate <= 0.02


def test_resolver_persists_embeddings_in_sqlite_across_restarts(tmp_path):
    class CountingEmbeddingProvider(DeterministicHashEmbeddingProvider):
        def __init__(self, dim: int = 256) -> None:
            super().__init__(dim=dim)
            self.embed_texts_calls: list[list[str]] = []
            self.embed_query_calls: list[str] = []

        def embed_texts(self, texts: list[str]) -> list[list[float]]:
            self.embed_texts_calls.append(list(texts))
            return super().embed_texts(texts)

        def embed_query(self, text: str) -> list[float]:
            self.embed_query_calls.append(text)
            return super().embed_texts([text])[0]

    db_file = str(tmp_path / "emb_cache.db")
    repo1 = KiranaRepository(db_file)
    shop, _ = repo1.create_shop(
        shop_name="Cache Shop", city="Pune", language="hi", upi_id="", username="u", password="p"
    )
    chana = repo1.create_item(shop.id, name="Chana Dal", unit="kg", price=100.0)
    repo1.add_alias(
        shop.id,
        item_id=chana.id,
        spoken="चना दाल",
        transliterated="chana dal",
        folded=normalise_text("chana dal"),
    )

    emb1 = CountingEmbeddingProvider()
    resolver1 = ItemResolver(emb1, repo=repo1)
    items1 = repo1.list_items(shop.id)
    aliases1 = repo1.list_aliases(shop.id)

    # First unmatched/Step-3 resolve embeds the catalog texts once and persists them to SQLite
    res1 = resolver1.resolve(
        spoken="कुछ अनजान चीज़",
        transliterated="kuch anjaan cheez",
        english=None,
        items=items1,
        aliases=aliases1,
    )
    assert res1.status == "needs_price"
    assert len(emb1.embed_texts_calls) == 1
    assert set(emb1.embed_texts_calls[0]) == {"Chana Dal", "चना दाल", "chana dal"}
    assert len(emb1.embed_query_calls) == 1
    repo1.close()

    # Simulate server restart with fresh repo + fresh resolver: catalog texts are NOT re-embedded
    repo2 = KiranaRepository(db_file)
    emb2 = CountingEmbeddingProvider()
    resolver2 = ItemResolver(emb2, repo=repo2)
    items2 = repo2.list_items(shop.id)
    aliases2 = repo2.list_aliases(shop.id)

    res2 = resolver2.resolve(
        spoken="दूसरा अनजान",
        transliterated="doosra anjaan",
        english=None,
        items=items2,
        aliases=aliases2,
    )
    assert res2.status == "needs_price"
    assert emb2.embed_texts_calls == []
    assert emb2.embed_query_calls == ["दूसरा अनजान"]

    # Adding a new item/alias only embeds the newly added text, never existing cached ones
    sugar = repo2.create_item(shop.id, name="Sugar", unit="kg", price=45.0)
    repo2.add_alias(
        shop.id,
        item_id=sugar.id,
        spoken="चीनी",
        transliterated="cheeni",
        folded=normalise_text("cheeni"),
    )
    res3 = resolver2.resolve(
        spoken="तीसरा अनजान",
        transliterated="teesra anjaan",
        english=None,
        items=repo2.list_items(shop.id),
        aliases=repo2.list_aliases(shop.id),
    )
    assert res3.status == "needs_price"
    assert len(emb2.embed_texts_calls) == 1
    assert set(emb2.embed_texts_calls[0]) == {"Sugar", "चीनी", "cheeni"}
    repo2.close()


def test_pack_size_aware_english_and_fuzzy_resolution():
    repo = KiranaRepository(":memory:")
    shop, _ = repo.create_shop(
        shop_name="Pack Shop", city="Chennai", language="en", upi_id="", username="u", password="p"
    )
    p250 = repo.create_item(
        shop.id, name="Aachi Masala 250g", category="packaged", pack_size="250g", unit="pack", price=50.0
    )
    p500 = repo.create_item(
        shop.id, name="Aachi Masala 500g", category="packaged", pack_size="500g", unit="pack", price=95.0
    )
    p1000 = repo.create_item(
        shop.id, name="Aachi Masala 1000g", category="packaged", pack_size="1000g", unit="pack", price=180.0
    )
    for it in (p250, p500, p1000):
        repo.add_alias(
            shop.id,
            item_id=it.id,
            spoken=it.name,
            transliterated=it.name,
            folded=normalise_text(it.name),
        )

    items = repo.list_items(shop.id)
    aliases = repo.list_aliases(shop.id)
    resolver = ItemResolver(DeterministicHashEmbeddingProvider(), repo=repo)

    # 1. English base name + pack_size="500 g" matches 500g SKU cleanly
    r500 = resolver.resolve(
        spoken="आची मसाला 500 ग्राम",
        transliterated="aachi masala 500g",
        english="Aachi Masala",
        pack_size="500 g",
        items=items,
        aliases=aliases,
    )
    assert r500.status == "matched"
    assert r500.method == "english_exact"
    assert r500.item and r500.item.id == p500.id

    # 2. Pack-size equivalence ("1kg" == "1000g")
    r1000 = resolver.resolve(
        spoken="aachi masala 1kg",
        transliterated="aachi masala 1kg",
        english="Aachi Masala",
        pack_size="1 kg",
        items=items,
        aliases=aliases,
    )
    assert r1000.status == "matched"
    assert r1000.item and r1000.item.id == p1000.id

    # 3. Missing pack_size when multiple variants exist -> needs_choice with pack_size on candidates
    r_ambig = resolver.resolve(
        spoken="aachi masala",
        transliterated="aachi masala",
        english="Aachi Masala",
        pack_size=None,
        items=items,
        aliases=aliases,
    )
    assert r_ambig.status == "needs_choice"
    assert {c.pack_size for c in r_ambig.candidates} == {"250g", "500g", "1000g"}

    # 4. Requested pack_size not in catalog (e.g. 200g) must NOT auto-match 250g/500g
    r_missing_size = resolver.resolve(
        spoken="aachi masala 200g",
        transliterated="aachi masala 200g",
        english="Aachi Masala",
        pack_size="200g",
        items=items,
        aliases=aliases,
    )
    assert r_missing_size.status != "matched"

    # 5. Even when DB item name lacks size (name="Aachi Masala", pack_size="250g"), mismatching pack_size must not match
    shop2, _ = repo.create_shop(
        shop_name="Pack Shop 2", city="Madurai", language="en", upi_id="", username="u2", password="p"
    )
    only_250 = repo.create_item(
        shop2.id, name="Aachi Masala", category="packaged", pack_size="250g", unit="pack", price=50.0
    )
    r_conflict = resolver.resolve(
        spoken="aachi masala 500g",
        transliterated="aachi masala 500g",
        english="Aachi Masala",
        pack_size="500g",
        items=repo.list_items(shop2.id),
        aliases=repo.list_aliases(shop2.id),
    )
    assert r_conflict.status != "matched"
    assert only_250.id
    repo.close()


def test_ensure_latin_transliteration_handles_indic_mixed_and_ascii():
    from app.nlp import ensure_latin_transliteration

    assert ensure_latin_transliteration("Parle-G 70g") == "Parle-G 70g"
    assert ensure_latin_transliteration("chana dal") == "chana dal"
    converted_hi = ensure_latin_transliteration("चना दाल")
    assert converted_hi.isascii()
    assert "chana" in converted_hi and "daal" in converted_hi
    mixed = ensure_latin_transliteration("Parle-G बिस्कुट")
    assert mixed.isascii()
    assert mixed.startswith("Parle-G ")
    assert ensure_latin_transliteration("   ") == ""
