from __future__ import annotations

import re
from typing import Literal

ItemCategory = Literal["loose", "packaged", "counted"]

INDIAN_NUMBER_WORDS: dict[str, float] = {
    "paav": 0.25,
    "pav": 0.25,
    "pao": 0.25,
    "quarter": 0.25,
    "aadha": 0.5,
    "adha": 0.5,
    "half": 0.5,
    "paune": 0.75,
    "ek": 1.0,
    "one": 1.0,
    "sawa": 1.25,
    "sava": 1.25,
    "dedh": 1.5,
    "do": 2.0,
    "two": 2.0,
    "dhai": 2.5,
    "adhaai": 2.5,
    "teen": 3.0,
    "three": 3.0,
    "char": 4.0,
    "chaar": 4.0,
    "four": 4.0,
    "paanch": 5.0,
    "panch": 5.0,
    "five": 5.0,
    "chhah": 6.0,
    "chhe": 6.0,
    "six": 6.0,
    "saat": 7.0,
    "seven": 7.0,
    "aath": 8.0,
    "eight": 8.0,
    "nau": 9.0,
    "nine": 9.0,
    "das": 10.0,
    "ten": 10.0,
    "paune do": 1.75,
    "sawa do": 2.25,
    "sade teen": 3.5,
    "sadhe teen": 3.5,
    "sade char": 4.5,
    "sadhe char": 4.5,
}

UNIT_ALIASES: dict[str, str] = {
    "kg": "kg",
    "kilo": "kg",
    "kilogram": "kg",
    "kilograms": "kg",
    "kgs": "kg",
    "g": "g",
    "gm": "g",
    "gms": "g",
    "gram": "g",
    "grams": "g",
    "l": "l",
    "ltr": "l",
    "ltrs": "l",
    "litre": "l",
    "litres": "l",
    "liter": "l",
    "liters": "l",
    "ml": "ml",
    "pcs": "pcs",
    "pc": "pcs",
    "piece": "pcs",
    "pieces": "pcs",
    "nag": "pcs",
    "pack": "pack",
    "pkt": "pack",
    "packet": "pack",
    "packets": "pack",
    "pouch": "pack",
    "bottle": "bottle",
    "dozen": "dozen",
    "darjan": "dozen",
    "bunch": "bunch",
    "guchha": "bunch",
    "jodi": "bunch",
}

# Conversion factors between compatible units -> factor to multiply qty in `from_unit` to express in `to_unit`
_UNIT_CONVERSIONS: dict[tuple[str, str], float] = {
    ("g", "kg"): 0.001,
    ("kg", "g"): 1000.0,
    ("ml", "l"): 0.001,
    ("l", "ml"): 1000.0,
    ("pcs", "dozen"): 1.0 / 12.0,
    ("dozen", "pcs"): 12.0,
}


def parse_indian_quantity(expr: str | float | int | None) -> float | None:
    if expr is None:
        return None
    if isinstance(expr, (int, float)):
        return float(expr) if expr > 0 else None
    text = expr.strip().lower()
    if not text:
        return None
    if text in INDIAN_NUMBER_WORDS:
        return INDIAN_NUMBER_WORDS[text]
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        val = float(text)
        return val if val > 0 else None
    frac = re.fullmatch(r"(\d+)\s*/\s*(\d+)", text)
    if frac and float(frac.group(2)) > 0:
        return float(frac.group(1)) / float(frac.group(2))
    return None


def normalise_unit(unit: str | None, default: str = "pcs") -> str:
    if not unit:
        return default
    clean = unit.strip().lower().rstrip(".")
    return UNIT_ALIASES.get(clean, clean or default)


def convert_quantity(qty: float, from_unit: str, to_unit: str) -> float | None:
    """Convert qty from `from_unit` to `to_unit` when compatible; returns None if incompatible."""
    u1 = normalise_unit(from_unit)
    u2 = normalise_unit(to_unit)
    if u1 == u2:
        return qty
    factor = _UNIT_CONVERSIONS.get((u1, u2))
    if factor is not None:
        return qty * factor
    return None


def infer_item_category(
    explicit: str | None = None,
    unit: str | None = None,
    pack_size: str | None = None,
) -> ItemCategory:
    """Resolve item category: explicit > pack_size > unit heuristic."""
    if explicit in ("loose", "packaged", "counted"):
        return explicit  # type: ignore[return-value]
    if pack_size and pack_size.strip():
        return "packaged"
    u = normalise_unit(unit, default="pcs")
    if u in ("kg", "g", "l", "ml"):
        return "loose"
    if u in ("pack", "bottle"):
        return "packaged"
    if u in ("pcs", "dozen", "bunch"):
        return "counted"
    return "loose"


def is_whole_number(qty: float) -> bool:
    return qty >= 1.0 and abs(qty - round(qty)) < 1e-6


def validate_category_qty(qty: float, category: ItemCategory) -> bool:
    """Loose items allow decimals; packaged & counted require whole-number quantities."""
    if qty <= 0:
        return False
    if category in ("packaged", "counted"):
        return is_whole_number(qty)
    return True


_PACK_TOKEN_RE = re.compile(
    r"\b(\d+(?:\.\d+)?)\s*(kg|kgs|kilo|kilogram|kilograms|g|gm|gms|gram|grams|l|ltr|ltrs|litre|litres|liter|liters|ml)\b",
    re.IGNORECASE,
)


def normalise_pack_size(pack_size: str | None) -> str:
    """Canonicalise pack sizes so variants like '500 gm', '500g', '1000g'/'1kg' compare cleanly."""
    if not pack_size:
        return ""
    raw = pack_size.strip().lower()
    if not raw:
        return ""
    m = _PACK_TOKEN_RE.fullmatch(raw)
    if m:
        val = float(m.group(1))
        unit = normalise_unit(m.group(2), default=m.group(2).lower())
        if unit == "g" and val >= 1000:
            val /= 1000.0
            unit = "kg"
        elif unit == "kg" and val < 1:
            val *= 1000.0
            unit = "g"
        elif unit == "ml" and val >= 1000:
            val /= 1000.0
            unit = "l"
        elif unit == "l" and val < 1:
            val *= 1000.0
            unit = "ml"
        num_str = str(int(val)) if abs(val - round(val)) < 1e-6 else f"{val:g}"
        return f"{num_str}{unit}"
    return re.sub(r"\s+", "", raw)


def extract_pack_size(text: str | None) -> str:
    """Extract and normalise an embedded pack size (e.g. '250g', '1 L') from item text."""
    if not text:
        return ""
    m = _PACK_TOKEN_RE.search(text)
    if not m:
        return ""
    return normalise_pack_size(m.group(0))


def strip_pack_size(text: str | None) -> str:
    """Remove embedded pack-size tokens so base product names can be compared."""
    if not text:
        return ""
    stripped = _PACK_TOKEN_RE.sub(" ", text)
    stripped = re.sub(r"\s+", " ", stripped).strip(" -_,")
    return stripped
