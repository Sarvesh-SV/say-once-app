from __future__ import annotations

from app.nlp.quantities import ItemCategory, convert_quantity, normalise_unit


def _effective_qty(
    qty: float,
    line_unit: str,
    target_unit: str,
    category: ItemCategory,
) -> tuple[float, str]:
    u_line = normalise_unit(line_unit)
    u_target = normalise_unit(target_unit, default=u_line)

    if category == "packaged":
        # Fixed-pack SKUs always bill by whole pack count (never convert g->kg across pack SKUs)
        return float(int(round(qty))) if abs(qty - round(qty)) < 1e-6 else float(qty), u_target

    if category == "counted":
        # Counted items allow pcs <-> dozen conversion, otherwise direct whole count
        if {u_line, u_target} <= {"pcs", "dozen"}:
            conv = convert_quantity(qty, u_line, u_target)
            if conv is not None:
                return conv, u_target
        return float(qty), u_target if u_line == u_target else u_line

    # Loose / measured items allow decimal weight/volume conversions (g<->kg, ml<->l)
    conv = convert_quantity(qty, u_line, u_target)
    if conv is None:
        return float(qty), u_line
    return conv, u_target


def compute_line_pricing(
    *,
    qty: float,
    line_unit: str,
    price: float,
    basis: str,
    item_unit: str | None = None,
    category: ItemCategory = "loose",
) -> tuple[float, float, str]:
    """Compute (unit_price_in_target_unit, line_total, target_unit) deterministically by category."""
    u_line = normalise_unit(line_unit)
    u_target_req = normalise_unit(item_unit, default=u_line) if item_unit else u_line
    eff_qty, u_target = _effective_qty(qty, u_line, u_target_req, category)

    if basis == "total":
        unit_price = round(float(price) / eff_qty, 4)
        line_total = round(float(price), 2)
        return unit_price, line_total, u_target

    unit_price = round(float(price), 4)
    line_total = round(eff_qty * unit_price, 2)
    return unit_price, line_total, u_target


def recompute_line_total_from_catalog(
    *,
    qty: float,
    line_unit: str,
    unit_price: float,
    item_unit: str,
    category: ItemCategory = "loose",
) -> float:
    eff_qty, _ = _effective_qty(qty, line_unit, item_unit, category)
    return round(eff_qty * float(unit_price), 2)


def compute_draft_total(draft_lines: list[dict]) -> float:
    total = 0.0
    for ln in draft_lines:
        if ln.get("status") == "resolved" and ln.get("line_total") is not None:
            total += float(ln["line_total"])
    return round(total, 2)
