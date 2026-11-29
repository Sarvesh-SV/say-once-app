from __future__ import annotations

import re
from indic_transliteration import sanscript

# Unicode script block ranges -> indic_transliteration sanscript scheme
_SCRIPT_RANGES: list[tuple[int, int, str]] = [
    (0x0900, 0x097F, sanscript.DEVANAGARI),
    (0x0980, 0x09FF, sanscript.BENGALI),
    (0x0A00, 0x0A7F, sanscript.GURMUKHI),
    (0x0A80, 0x0AFF, sanscript.GUJARATI),
    (0x0B00, 0x0B7F, sanscript.ORIYA),
    (0x0B80, 0x0BFF, sanscript.TAMIL),
    (0x0C00, 0x0C7F, sanscript.TELUGU),
    (0x0C80, 0x0CFF, sanscript.KANNADA),
    (0x0D00, 0x0D7F, sanscript.MALAYALAM),
]

_FILLER_WORDS = frozenset(
    {
        "ka",
        "ke",
        "ki",
        "ko",
        "wala",
        "wali",
        "wale",
        "packet",
        "pkt",
        "pack",
        "pouch",
        "bottle",
        "dabba",
        "tin",
        "box",
        "piece",
        "pieces",
        "pcs",
        "kg",
        "kilo",
        "gram",
        "gm",
        "gms",
        "g",
        "l",
        "ltr",
        "ml",
        "ek",
        "do",
        "rs",
        "rupay",
        "rupee",
        "rupees",
        "please",
        "bhaiya",
        "bhai",
        "dena",
        "chahiye",
        "laga",
    }
)

# Partial/generic category words that must always be confirmed and never auto-learned as aliases
PARTIAL_WORDS = frozenset(
    {
        "dal",
        "daal",
        "tel",
        "oil",
        "ata",
        "atta",
        "caval",
        "kaval",
        "rice",
        "masala",
        "biskit",
        "biscuit",
        "sabun",
        "soap",
        "dudh",
        "milk",
        "cai",
        "kai",
        "tea",
        "namkin",
        "namkeen",
        "sakar",
        "shakkar",
        "powder",
        "patti",
        "pati",
    }
)


def _detect_char_script(ch: str) -> str | None:
    cp = ord(ch)
    for lo, hi, scheme in _SCRIPT_RANGES:
        if lo <= cp <= hi:
            return scheme
    return None


def indic_to_latin(text: str) -> str:
    """Transliterate any Indic script spans to clean Latin while preserving ASCII/brands."""
    if not text:
        return ""
    out: list[str] = []
    buf: list[str] = []
    cur_scheme: str | None = None

    def flush() -> None:
        nonlocal buf, cur_scheme
        if not buf:
            return
        chunk = "".join(buf)
        if cur_scheme is not None:
            itrans = sanscript.transliterate(chunk, cur_scheme, sanscript.ITRANS)
            out.append(_clean_itrans(itrans))
        else:
            out.append(chunk)
        buf = []
        cur_scheme = None

    for ch in text:
        scheme = _detect_char_script(ch)
        if scheme == cur_scheme:
            buf.append(ch)
        else:
            flush()
            cur_scheme = scheme
            buf.append(ch)
    flush()
    return "".join(out)


def _clean_itrans(itrans: str) -> str:
    """Convert ITRANS markers into natural Latin tokens, marking inherent trailing schwa cleanly."""
    s = itrans
    # Common ITRANS diacritic sequences
    s = s.replace(".D", "d").replace(".d", "d")
    s = s.replace(".N", "n").replace("~N", "n").replace("~n", "n")
    s = s.replace("M", "n").replace("H", "")
    s = s.replace("Sh", "sh").replace("Ch", "ch")
    s = s.replace("R^i", "ri").replace("RRi", "ri")
    # Convert uppercase ITRANS long vowels before lowercasing so we distinguish 'A' (aa) from schwa 'a'
    s = s.replace("A", "aa").replace("I", "ii").replace("U", "uu")
    # Drop inherent trailing single schwa 'a' on words >= 4 chars (unless preceded by 'a', i.e. long 'aa')
    words = []
    for w in s.split():
        if len(w) >= 4 and w.endswith("a") and not w.endswith("aa"):
            w = w[:-1]
        words.append(w)
    return " ".join(words)


def ensure_latin_transliteration(text: str) -> str:
    """Ensure a transliterated string uses Latin script, converting any Indic spans."""
    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        return ""
    if any(_detect_char_script(ch) is not None for ch in cleaned):
        return " ".join(indic_to_latin(cleaned).split())
    return cleaned


def fold_phonetic(token: str) -> str:
    """Apply sound folding (ch/c->k, sh->s, aa->a, w->v), collapse repeats, drop trailing schwa."""
    t = token.lower().strip()
    if not t:
        return ""
    # Drop trailing schwa on clearly Sanskritized/ITRANS consonant-final words (>= 6 chars, not 'aa')
    if len(t) >= 6 and t.endswith("a") and not t.endswith("aa"):
        t = t[:-1]

    # Sound folding rules
    t = t.replace("ch", "k")
    t = t.replace("c", "k")
    t = t.replace("sh", "s")
    t = t.replace("ph", "f")
    t = t.replace("w", "v")
    t = t.replace("z", "j")
    t = t.replace("aa", "a")
    t = t.replace("ee", "i")
    t = t.replace("ii", "i")
    t = t.replace("oo", "u")
    t = t.replace("uu", "u")

    # Collapse repeated adjacent characters (e.g. 'kk'->'k', 'tt'->'t', 'll'->'l')
    t = re.sub(r"(.)\1+", r"\1", t)
    return t


def normalise_text(text: str, *, keep_spaces: bool = False) -> str:
    """Full pipeline: Indic->Latin, lowercase, drop fillers, phonetic fold, collapse repeats."""
    if not text:
        return ""
    latin = indic_to_latin(text)
    cleaned = re.sub(r"[^a-zA-Z0-9\s]", " ", latin).lower()
    raw_tokens = [tok for tok in cleaned.split() if tok]
    # Drop fillers before and after phonetic folding (e.g. ITRANS 'kA' -> 'kaa' -> 'ka')
    folded_pairs = [(tok, fold_phonetic(tok)) for tok in raw_tokens]
    filtered = [
        f_tok
        for raw_tok, f_tok in folded_pairs
        if f_tok and raw_tok not in _FILLER_WORDS and f_tok not in _FILLER_WORDS
    ]
    tokens = filtered if filtered else [f_tok for _, f_tok in folded_pairs if f_tok]
    return " ".join(tokens) if keep_spaces else "".join(tokens)


def is_partial_word(text: str) -> bool:
    """True when query is a single generic category word like 'dal' or 'oil'."""
    spaced = normalise_text(text, keep_spaces=True)
    tokens = spaced.split()
    if len(tokens) != 1:
        return False
    tok = tokens[0]
    raw_tok = re.sub(r"[^a-z0-9]", "", indic_to_latin(text).lower())
    return tok in PARTIAL_WORDS or raw_tok in PARTIAL_WORDS
