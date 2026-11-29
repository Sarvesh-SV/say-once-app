from __future__ import annotations

import csv
import io
from typing import Any

from app.db.repository import KiranaRepository, RepositoryError
from app.nlp.normaliser import ensure_latin_transliteration, is_partial_word, normalise_text
from app.nlp.quantities import infer_item_category, normalise_unit
from app.nlp.seeds import get_seed_aliases_for_item_name


def import_catalog_csv(
    repo: KiranaRepository,
    *,
    shop_id: int,
    csv_text: str,
    changed_by: int | None = None,
) -> dict[str, Any]:
    """Import items from CSV (columns: name, unit, price, [stock], [aliases])."""
    reader = csv.DictReader(io.StringIO(csv_text.strip()))
    if not reader.fieldnames:
        raise RepositoryError("CSV is empty or missing header row", 400)

    # Normalise header lookup
    created_count = 0
    updated_count = 0
    aliases_added = 0
    errors: list[str] = []

    for row_idx, raw_row in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): (v or "").strip() for k, v in raw_row.items()}
        name = row.get("name") or row.get("item") or row.get("item_name") or ""
        if not name:
            errors.append(f"Row {row_idx}: missing item name")
            continue
        unit = normalise_unit(row.get("unit"), default="pcs")
        pack_size = row.get("pack_size") or ""
        raw_cat = (row.get("category") or "").lower()
        category = infer_item_category(raw_cat or None, unit, pack_size)
        price_str = row.get("price") or row.get("rate") or ""
        try:
            price = float(price_str)
            if price < 0:
                raise ValueError("negative price")
        except ValueError:
            errors.append(f"Row {row_idx} ({name}): invalid price '{price_str}'")
            continue

        stock: float | None = None
        stock_str = row.get("available_units") or row.get("available") or row.get("stock") or ""
        if stock_str:
            try:
                stock = float(stock_str)
                if stock < 0:
                    raise ValueError("negative stock")
            except ValueError:
                errors.append(f"Row {row_idx} ({name}): invalid stock '{stock_str}'")
                continue

        total_units: float | None = None
        total_str = row.get("total_units") or row.get("total") or ""
        if total_str:
            try:
                total_units = float(total_str)
                if total_units < 0:
                    raise ValueError("negative total_units")
            except ValueError:
                errors.append(f"Row {row_idx} ({name}): invalid total_units '{total_str}'")
                continue

        units_sold: float | None = None
        sold_str = row.get("units_sold") or row.get("sold") or ""
        if sold_str:
            try:
                units_sold = float(sold_str)
                if units_sold < 0:
                    raise ValueError("negative units_sold")
            except ValueError:
                errors.append(f"Row {row_idx} ({name}): invalid units_sold '{sold_str}'")
                continue

        existing = [
            it for it in repo.list_items(shop_id, search=name, limit=20)
            if it.name.strip().lower() == name.lower()
        ]
        if existing:
            item = repo.update_item(
                shop_id,
                existing[0].id,
                category=category,
                pack_size=pack_size,
                unit=unit,
                price=price,
                stock=stock,
                total_units=total_units,
                units_sold=units_sold,
                changed_by=changed_by,
                source="import",
            )
            updated_count += 1
        else:
            item = repo.create_item(
                shop_id,
                name=name,
                category=category,
                pack_size=pack_size,
                unit=unit,
                price=price,
                stock=stock,
                total_units=total_units,
                units_sold=units_sold if units_sold is not None else 0.0,
                changed_by=changed_by,
                source="import",
            )
            created_count += 1

        # Add default folded name alias + seed synonyms + custom CSV aliases
        candidate_aliases: list[tuple[str, str, str, str]] = [
            (name, name, "en", "import")
        ]
        for sp, tr, lg in get_seed_aliases_for_item_name(name):
            candidate_aliases.append((sp, tr, lg, "seed"))
        raw_aliases = row.get("aliases") or ""
        for part in [p.strip() for p in raw_aliases.replace("|", ";").split(";") if p.strip()]:
            candidate_aliases.append((part, ensure_latin_transliteration(part), "hi", "import"))

        for sp, tr, lg, src in candidate_aliases:
            folded = normalise_text(tr or sp)
            if not folded or is_partial_word(tr or sp):
                continue
            _, created = repo.add_alias(
                shop_id,
                item_id=item.id,
                spoken=sp,
                transliterated=tr,
                folded=folded,
                lang=lg,
                source=src,  # type: ignore[arg-type]
            )
            if created:
                aliases_added += 1

    return {
        "created": created_count,
        "updated": updated_count,
        "aliases_added": aliases_added,
        "errors": errors,
    }
