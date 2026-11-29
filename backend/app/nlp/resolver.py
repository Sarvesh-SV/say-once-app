from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal, Sequence
from rapidfuzz import fuzz

from app.db.models import AliasRecord, ItemRecord
from app.embeddings.base import EmbeddingProvider
from app.nlp.normaliser import is_partial_word, normalise_text
from app.nlp.quantities import extract_pack_size, normalise_pack_size, strip_pack_size

if TYPE_CHECKING:
    from app.db.repository import KiranaRepository


ResolveStatus = Literal["matched", "needs_choice", "needs_price"]


@dataclass
class CandidateHit:
    item_id: int
    item_name: str
    unit: str
    price: float
    score: float
    pack_size: str = ""
    fuzzy_score: float = 0.0
    embedding_score: float = 0.0


@dataclass
class ResolveResult:
    status: ResolveStatus
    item: ItemRecord | None = None
    confidence: float = 0.0
    method: str = ""
    candidates: list[CandidateHit] = field(default_factory=list)


@dataclass
class CatalogIndex:
    """Pre-indexed per-shop catalog structures reused across lines in a turn."""

    items: list[ItemRecord]
    item_by_id: dict[int, ItemRecord]
    item_folded_forms: dict[int, set[str]]
    item_spaced_tokens: dict[int, list[str]]
    item_packs: dict[int, str]
    item_base_names: dict[int, str]
    text_to_item_ids: dict[str, list[int]]
    unique_raw_texts: list[str]


class ItemResolver:
    """Ordered kirana item resolver:
    1. english vs item name exact -> matched
    2. transliterated vs stored aliases (normalised): exact, or fuzzy >= 0.88 with >= 0.08 margin -> matched
    3. spoken vs alias embeddings -> candidates only; may boost a >= 0.60 fuzzy hit; never resolves alone
    4. Candidates but no confident match -> needs_choice
    5. No candidates -> needs_price
    """

    FUZZY_MATCH_THRESHOLD = 0.88
    FUZZY_MARGIN_THRESHOLD = 0.08
    FUZZY_BOOST_MIN = 0.60
    FUZZY_CANDIDATE_MIN = 0.55
    EMBEDDING_CANDIDATE_MIN = 0.55
    _MAX_MEM_VECTORS = 20000

    def __init__(
        self,
        embedding_provider: EmbeddingProvider | None = None,
        repo: KiranaRepository | None = None,
    ) -> None:
        self._emb = embedding_provider
        self._repo = repo
        self._mem_vectors: dict[tuple[str, str], list[float]] = {}

    def attach_repo(self, repo: KiranaRepository) -> None:
        """Attach a repository for SQLite-backed embedding persistence if not yet set."""
        if self._repo is None:
            self._repo = repo

    def build_catalog_index(
        self, items: list[ItemRecord], aliases: list[AliasRecord]
    ) -> CatalogIndex:
        """Build per-item folded forms and deduplicated raw texts using pre-folded SQLite columns."""
        item_by_id = {it.id: it for it in items}
        item_folded_forms: dict[int, set[str]] = {}
        item_spaced_tokens: dict[int, list[str]] = {}
        item_packs: dict[int, str] = {}
        item_base_names: dict[int, str] = {}
        text_to_item_ids: dict[str, list[int]] = {}
        seen_item_texts: dict[int, set[str]] = {}

        def _add_raw_text(iid: int, raw: str) -> None:
            txt = raw.strip()
            if not txt:
                return
            owned = seen_item_texts.setdefault(iid, set())
            if txt not in owned:
                owned.add(txt)
                text_to_item_ids.setdefault(txt, []).append(iid)

        for it in items:
            folded = it.name_folded or normalise_text(it.name)
            spaced = it.name_spaced_folded or normalise_text(it.name, keep_spaces=True)
            item_folded_forms[it.id] = {folded} if folded else set()
            item_spaced_tokens[it.id] = spaced.split() if spaced else []
            item_packs[it.id] = normalise_pack_size(it.pack_size) or extract_pack_size(it.name)
            item_base_names[it.id] = strip_pack_size(it.name).lower()
            _add_raw_text(it.id, it.name)

        for al in aliases:
            if al.item_id in item_by_id:
                if al.folded:
                    item_folded_forms[al.item_id].add(al.folded)
                if al.spoken:
                    _add_raw_text(al.item_id, al.spoken)
                if al.transliterated:
                    _add_raw_text(al.item_id, al.transliterated)

        return CatalogIndex(
            items=items,
            item_by_id=item_by_id,
            item_folded_forms=item_folded_forms,
            item_spaced_tokens=item_spaced_tokens,
            item_packs=item_packs,
            item_base_names=item_base_names,
            text_to_item_ids=text_to_item_ids,
            unique_raw_texts=list(text_to_item_ids.keys()),
        )

    @staticmethod
    def _make_candidate(
        it: ItemRecord,
        score: float,
        *,
        fuzzy_score: float = 0.0,
        embedding_score: float = 0.0,
    ) -> CandidateHit:
        return CandidateHit(
            item_id=it.id,
            item_name=it.name,
            unit=it.unit,
            price=it.price,
            score=round(score, 4),
            pack_size=it.pack_size,
            fuzzy_score=round(fuzzy_score, 4),
            embedding_score=round(embedding_score, 4),
        )

    @staticmethod
    def _pack_conflicts(item_pack: str, query_pack: str) -> bool:
        return bool(query_pack and item_pack and item_pack != query_pack)

    def _get_vectors_for_texts(self, texts: Sequence[str]) -> dict[str, list[float]]:
        """Fetch vectors from memory -> SQLite text_embeddings -> embedding provider (write-through)."""
        if self._emb is None or not texts:
            return {}
        unique_texts = list(dict.fromkeys(t.strip() for t in texts if t and t.strip()))
        if not unique_texts:
            return {}

        model_key = self._emb.model_key
        vectors: dict[str, list[float]] = {}
        missing_mem: list[str] = []

        for t in unique_texts:
            cached = self._mem_vectors.get((model_key, t))
            if cached is not None:
                vectors[t] = cached
            else:
                missing_mem.append(t)

        still_missing = missing_mem
        if missing_mem and self._repo is not None:
            db_hits = self._repo.get_embeddings(model_key, missing_mem)
            if db_hits:
                if len(self._mem_vectors) + len(db_hits) > self._MAX_MEM_VECTORS:
                    self._mem_vectors.clear()
                for t, vec in db_hits.items():
                    self._mem_vectors[(model_key, t)] = vec
                    vectors[t] = vec
                still_missing = [t for t in missing_mem if t not in db_hits]

        if still_missing:
            new_vecs = self._emb.embed_texts(still_missing)
            to_persist: dict[str, list[float]] = {}
            if len(self._mem_vectors) + len(still_missing) > self._MAX_MEM_VECTORS:
                self._mem_vectors.clear()
            for t, vec in zip(still_missing, new_vecs):
                self._mem_vectors[(model_key, t)] = vec
                vectors[t] = vec
                to_persist[t] = vec
            if to_persist and self._repo is not None:
                self._repo.upsert_embeddings(model_key, to_persist)

        return vectors

    def warm_records(
        self,
        *,
        items: Sequence[ItemRecord] = (),
        aliases: Sequence[AliasRecord] = (),
    ) -> int:
        """Precompute and persist embeddings for newly created items/aliases."""
        if self._emb is None:
            return 0
        texts: list[str] = []
        for it in items:
            if it.name:
                texts.append(it.name)
        for al in aliases:
            if al.spoken:
                texts.append(al.spoken)
            if al.transliterated:
                texts.append(al.transliterated)
        if not texts:
            return 0
        return len(self._get_vectors_for_texts(texts))

    def warm_shop(self, shop_id: int) -> int:
        """Precompute and persist embeddings for an entire shop's active catalog & aliases."""
        if self._emb is None or self._repo is None:
            return 0
        items = self._repo.list_items(shop_id, limit=500)
        aliases = self._repo.list_aliases(shop_id)
        return self.warm_records(items=items, aliases=aliases)

    def resolve(
        self,
        *,
        spoken: str,
        transliterated: str,
        english: str | None,
        items: list[ItemRecord],
        aliases: list[AliasRecord],
        pack_size: str | None = None,
        catalog_index: CatalogIndex | None = None,
    ) -> ResolveResult:
        if not items:
            return ResolveResult(status="needs_price", method="empty_catalog")

        index = catalog_index or self.build_catalog_index(items, aliases)
        item_by_id = index.item_by_id
        item_folded_forms = index.item_folded_forms

        q_trans = normalise_text(transliterated or spoken)
        q_spoken_norm = normalise_text(spoken)
        query_folded = q_trans or q_spoken_norm
        explicit_pack = normalise_pack_size(pack_size)
        q_pack = (
            explicit_pack
            or extract_pack_size(english)
            or extract_pack_size(transliterated)
            or extract_pack_size(spoken)
        )

        # Partial-name guard: generic words ("dal", "oil", "rice") are ALWAYS confirmed
        partial = is_partial_word(transliterated or spoken) or is_partial_word(spoken)
        if partial and query_folded:
            partial_cands = self._find_partial_candidates(
                query_folded, items, item_folded_forms, index.item_spaced_tokens
            )
            if partial_cands:
                return ResolveResult(
                    status="needs_choice",
                    method="partial_confirm",
                    candidates=partial_cands[:4],
                )

        # Step 1: english vs item name (+ pack_size) exact -> matched
        if english and english.strip() and not is_partial_word(english):
            eng_low = english.strip().lower()
            eng_base = strip_pack_size(english).lower()
            exact_name_hits = [it for it in items if it.name.strip().lower() == eng_low]
            base_name_hits = [
                it
                for it in items
                if eng_base and index.item_base_names.get(it.id, "") == eng_base
            ]
            combined_pool = list({it.id: it for it in (*exact_name_hits, *base_name_hits)}.values())

            if q_pack:
                pack_hits = [
                    it
                    for it in combined_pool
                    if index.item_packs.get(it.id, "") == q_pack
                ]
                if len(pack_hits) == 1:
                    return ResolveResult(
                        status="matched",
                        item=pack_hits[0],
                        confidence=1.0,
                        method="english_exact",
                    )
                if len(pack_hits) > 1:
                    return ResolveResult(
                        status="needs_choice",
                        method="english_exact_tie",
                        candidates=[
                            self._make_candidate(it, 1.0, fuzzy_score=1.0)
                            for it in pack_hits[:4]
                        ],
                    )
                # Loose/un-packaged items whose exact name matched when pack_size wasn't explicitly set
                if not explicit_pack:
                    non_packaged_exact = [
                        it
                        for it in exact_name_hits
                        if not index.item_packs.get(it.id, "") and it.category != "packaged"
                    ]
                    if len(non_packaged_exact) == 1:
                        return ResolveResult(
                            status="matched",
                            item=non_packaged_exact[0],
                            confidence=1.0,
                            method="english_exact",
                        )
                if combined_pool:
                    return ResolveResult(
                        status="needs_choice",
                        method="pack_size_mismatch",
                        candidates=[
                            self._make_candidate(it, 0.85, fuzzy_score=0.85)
                            for it in combined_pool[:4]
                        ],
                    )
            else:
                sized_variants = [
                    it for it in base_name_hits if index.item_packs.get(it.id, "")
                ]
                if len(sized_variants) > 1:
                    return ResolveResult(
                        status="needs_choice",
                        method="pack_size_choice",
                        candidates=[
                            self._make_candidate(it, 0.90, fuzzy_score=0.90)
                            for it in base_name_hits[:4]
                        ],
                    )
                if len(exact_name_hits) == 1:
                    return ResolveResult(
                        status="matched",
                        item=exact_name_hits[0],
                        confidence=1.0,
                        method="english_exact",
                    )
                if len(exact_name_hits) > 1:
                    return ResolveResult(
                        status="needs_choice",
                        method="english_exact_tie",
                        candidates=[
                            self._make_candidate(it, 1.0, fuzzy_score=1.0)
                            for it in exact_name_hits[:4]
                        ],
                    )

        # Step 2a: normalised query vs stored aliases / item names exact (respecting pack_size)
        if query_folded:
            exact_hits: list[int] = []
            for item_id, forms in item_folded_forms.items():
                if self._pack_conflicts(index.item_packs.get(item_id, ""), q_pack):
                    continue
                if query_folded in forms or (q_spoken_norm and q_spoken_norm in forms):
                    exact_hits.append(item_id)

            if not exact_hits and q_pack:
                base_q_folded = normalise_text(strip_pack_size(transliterated or spoken))
                if base_q_folded:
                    for item_id, forms in item_folded_forms.items():
                        if index.item_packs.get(item_id, "") == q_pack and base_q_folded in forms:
                            exact_hits.append(item_id)

            if len(exact_hits) == 1:
                it = item_by_id[exact_hits[0]]
                return ResolveResult(
                    status="matched",
                    item=it,
                    confidence=1.0,
                    method="alias_exact",
                )
            if len(exact_hits) > 1:
                cands = [
                    self._make_candidate(item_by_id[iid], 1.0, fuzzy_score=1.0)
                    for iid in exact_hits[:4]
                ]
                return ResolveResult(
                    status="needs_choice",
                    method="alias_exact_tie",
                    candidates=cands,
                )

        # Step 2b: fuzzy >= 0.88 with >= 0.08 margin
        fuzzy_scores: dict[int, float] = {}
        if query_folded:
            for item_id, forms in item_folded_forms.items():
                best = 0.0
                for form in forms:
                    if not form:
                        continue
                    s_ratio = fuzz.ratio(query_folded, form) / 100.0
                    s_wratio = fuzz.WRatio(query_folded, form) / 100.0
                    # Penalize pure short substring inflation on WRatio unless token length is close
                    len_ratio = min(len(query_folded), len(form)) / max(len(query_folded), len(form))
                    score = max(s_ratio, s_wratio * (0.85 + 0.15 * len_ratio))
                    if score > best:
                        best = score
                fuzzy_scores[item_id] = best

            ranked_fuzzy = sorted(fuzzy_scores.items(), key=lambda kv: kv[1], reverse=True)
            top_id, top_f = ranked_fuzzy[0]
            second_f = ranked_fuzzy[1][1] if len(ranked_fuzzy) > 1 else 0.0

            if (
                not partial
                and not self._pack_conflicts(index.item_packs.get(top_id, ""), q_pack)
                and top_f >= self.FUZZY_MATCH_THRESHOLD
                and (top_f - second_f) >= self.FUZZY_MARGIN_THRESHOLD
            ):
                return ResolveResult(
                    status="matched",
                    item=item_by_id[top_id],
                    confidence=round(top_f, 4),
                    method="fuzzy",
                )

        # Step 3: spoken vs alias embeddings -> candidates only; may boost a >= 0.60 fuzzy hit; never resolves alone
        emb_scores: dict[int, float] = {it.id: 0.0 for it in items}
        if self._emb is not None and (spoken.strip() or transliterated.strip()):
            q_text = spoken.strip() or transliterated.strip()
            q_vec = self._emb.embed_query(q_text)
            vec_by_text = self._get_vectors_for_texts(index.unique_raw_texts)
            for txt, vec in vec_by_text.items():
                sim = EmbeddingProvider.cosine_similarity(q_vec, vec)
                for iid in index.text_to_item_ids.get(txt, ()):
                    if sim > emb_scores[iid]:
                        emb_scores[iid] = sim

            # Apply embedding boost ONLY to >= 0.60 fuzzy hits (never resolves alone)
            boosted_scores: dict[int, float] = {}
            for iid in item_by_id:
                f_score = fuzzy_scores.get(iid, 0.0)
                e_score = emb_scores.get(iid, 0.0)
                if f_score >= self.FUZZY_BOOST_MIN and e_score >= 0.65:
                    boosted_scores[iid] = min(1.0, f_score + 0.18 * (e_score - 0.50))
                else:
                    boosted_scores[iid] = f_score

            ranked_boosted = sorted(boosted_scores.items(), key=lambda kv: kv[1], reverse=True)
            b_top_id, b_top_score = ranked_boosted[0]
            b_second_score = ranked_boosted[1][1] if len(ranked_boosted) > 1 else 0.0
            if (
                not partial
                and not self._pack_conflicts(index.item_packs.get(b_top_id, ""), q_pack)
                and fuzzy_scores.get(b_top_id, 0.0) >= self.FUZZY_BOOST_MIN
                and b_top_score >= self.FUZZY_MATCH_THRESHOLD
                and (b_top_score - b_second_score) >= self.FUZZY_MARGIN_THRESHOLD
            ):
                return ResolveResult(
                    status="matched",
                    item=item_by_id[b_top_id],
                    confidence=round(b_top_score, 4),
                    method="fuzzy_embedding_boost",
                )

        # Step 4: Candidates but no confident match -> ask "which one, or new item?"
        candidates: list[CandidateHit] = []
        for it in items:
            f_s = fuzzy_scores.get(it.id, 0.0)
            e_s = emb_scores.get(it.id, 0.0)
            token_overlap = bool(
                query_folded
                and any(
                    (query_folded in form or form in query_folded) and len(min(query_folded, form, key=len)) >= 3
                    for form in item_folded_forms[it.id]
                    if form
                )
            )
            if f_s >= self.FUZZY_CANDIDATE_MIN or e_s >= self.EMBEDDING_CANDIDATE_MIN or token_overlap:
                combined = max(f_s, e_s * 0.85, 0.62 if token_overlap else 0.0)
                candidates.append(
                    self._make_candidate(
                        it,
                        combined,
                        fuzzy_score=f_s,
                        embedding_score=e_s,
                    )
                )

        candidates.sort(key=lambda c: c.score, reverse=True)
        if candidates:
            return ResolveResult(
                status="needs_choice",
                method="candidates",
                candidates=candidates[:4],
            )

        # Step 5: No candidates -> ask the rate
        return ResolveResult(status="needs_price", method="no_candidates")

    def _find_partial_candidates(
        self,
        query_folded: str,
        items: list[ItemRecord],
        item_folded_forms: dict[int, set[str]],
        item_spaced_tokens: dict[int, list[str]] | None = None,
    ) -> list[CandidateHit]:
        hits: list[CandidateHit] = []
        for it in items:
            if item_spaced_tokens is not None and it.id in item_spaced_tokens:
                spaced_name = item_spaced_tokens[it.id]
            else:
                spaced = it.name_spaced_folded or normalise_text(it.name, keep_spaces=True)
                spaced_name = spaced.split() if spaced else []
            forms = item_folded_forms[it.id]
            matched_token = query_folded in spaced_name or any(
                query_folded in form for form in forms if form
            )
            if matched_token:
                hits.append(self._make_candidate(it, 0.70, fuzzy_score=0.70))
        return hits
