"""Pure string-transformation logic for "smart" (semantic, human-readable) codes -
no database access here on purpose, so the abbreviation rules can be tested and
reasoned about in isolation from collision handling (see app/services/sku.py for the
DB-aware wrapper that actually assigns these to a record, retrying on collision).

Replaces the earlier sequential V0001/B0001 scheme for Variant SKU and Billing Code -
see app/services/sku.py's module docstring for that history. Product Model's own
model_code (the M-series) is unaffected - this generator only covers the two codes
explicitly asked for: a full product SKU (brand+model+variant+color in one code) and
a billing/GST party code.
"""

import re

# Curated abbreviations for colors seen often enough to deserve a specific code
# instead of the generic fallback - extend freely, nothing else depends on this set
# being complete (see _abbreviate_color's fallback for anything not listed).
_COLOR_CODES = {
    "black": "BLK", "white": "WHT", "blue": "BLU", "red": "RED", "green": "GRN",
    "gold": "GLD", "silver": "SLV", "grey": "GRY", "gray": "GRY", "purple": "PPL",
    "pink": "PNK", "yellow": "YLW", "orange": "ORG", "bronze": "BRZ", "beige": "BEG",
    "titanium": "TIT", "graphite": "GRPH", "midnight": "MDNT", "starlight": "STLT",
    "cream": "CRM", "maroon": "MRN", "navy": "NVY", "teal": "TEL", "violet": "VLT",
}

# 2-letter Indian state/UT codes (the common vehicle-registration convention) -
# extend as needed; anything missing falls back to its own first 2 letters.
_STATE_CODES = {
    "andhra pradesh": "AP", "arunachal pradesh": "AR", "assam": "AS", "bihar": "BR",
    "chhattisgarh": "CG", "goa": "GA", "gujarat": "GJ", "haryana": "HR",
    "himachal pradesh": "HP", "jharkhand": "JH", "karnataka": "KA", "kerala": "KL",
    "madhya pradesh": "MP", "maharashtra": "MH", "manipur": "MN", "meghalaya": "ML",
    "mizoram": "MZ", "nagaland": "NL", "odisha": "OD", "punjab": "PB",
    "rajasthan": "RJ", "sikkim": "SK", "tamil nadu": "TN", "telangana": "TS",
    "tripura": "TR", "uttar pradesh": "UP", "uttarakhand": "UK", "west bengal": "WB",
    "delhi": "DL", "jammu and kashmir": "JK", "ladakh": "LA", "puducherry": "PY",
    "chandigarh": "CH",
}

_COMPANY_SUFFIXES = {"pvt", "private", "ltd", "limited", "llp", "inc", "co"}


def _letters_only(text: str) -> str:
    return re.sub(r"[^A-Za-z]", "", text or "")


def _words(text: str) -> list[str]:
    return re.findall(r"[A-Za-z0-9]+", text or "")


class CodeGenerator:
    """Stateless - every method is a pure function of its inputs. All methods
    accept a missing/blank input gracefully (return "" for that segment rather
    than raising), and every returned code is strictly uppercase."""

    def generate_product_sku(
        self, brand: str | None, model: str | None, variant_spec: str | None, color: str | None
    ) -> str:
        parts = [
            self._abbreviate_brand(brand),
            self._abbreviate_model(model),
            self._abbreviate_variant(variant_spec),
            self._abbreviate_color(color),
        ]
        return "-".join(p for p in parts if p)

    def generate_model_code(self, brand: str | None, model: str | None) -> str:
        """Brand + Model abbreviation only - the same building blocks as
        generate_product_sku, without the variant/color segments a bare Model
        doesn't have. "Motorola" / "g37 power" -> "MOT-G37P"."""
        parts = [self._abbreviate_brand(brand), self._abbreviate_model(model)]
        return "-".join(p for p in parts if p)

    def generate_billing_code(
        self, state: str | None, city: str | None, company_name: str | None
    ) -> str:
        parts = [
            self._abbreviate_state(state),
            self._abbreviate_city(city),
            self._abbreviate_company(company_name),
        ]
        body = "-".join(p for p in parts if p)
        return f"B-{body}" if body else "B"

    # ---- brand ----------------------------------------------------------

    def _abbreviate_brand(self, brand: str | None) -> str:
        """First 3 letters, uppercase - e.g. "Motorola" -> "MOT"."""
        letters = _letters_only(brand)
        return letters[:3].upper()

    # ---- model ------------------------------------------------------------

    def _abbreviate_model(self, model: str | None) -> str:
        """Alphanumeric tokens, each abbreviated in place: a pure-alpha word keeps
        only its first letter ("Pro" -> "P"), a pure-digit token is kept whole
        ("15" -> "15"), and a mixed alphanumeric token (a model number like "g37")
        is kept whole, uppercased. "iPhone 15 Pro Max" -> "I15PM";
        "g37 power" -> "G37P".
        """
        parts = []
        for tok in _words(model):
            if tok.isdigit():
                parts.append(tok)
            elif any(ch.isdigit() for ch in tok):
                parts.append(tok.upper())
            else:
                parts.append(tok[0].upper())
        return "".join(parts)

    # ---- variant / storage --------------------------------------------

    def _abbreviate_variant(self, variant_spec: str | None) -> str:
        """Numbers plus a G/T unit letter - e.g. "128 GB" -> "128G", "1 TB" -> "1T".
        Also handles this project's own "RAM/Storage" shorthand (e.g. "4/128"),
        which has no explicit unit letter to extract: the storage figure (the
        last number) is used, defaulting to a "G" (GB) suffix unless "TB"
        appears in the text.
        """
        if not variant_spec:
            return ""
        text = variant_spec.strip()

        explicit = re.search(r"(\d+)\s*([GgTt])", text)
        if explicit:
            return f"{explicit.group(1)}{explicit.group(2).upper()}"

        numbers = re.findall(r"\d+", text)
        if numbers:
            storage = numbers[-1]
            unit = "T" if "tb" in text.lower() else "G"
            return f"{storage}{unit}"

        return _letters_only(text).upper()

    # ---- color ------------------------------------------------------------

    def _abbreviate_color(self, color: str | None) -> str:
        """Curated 3-4 letter codes for common colors ("Black" -> "BLK"); a
        multi-word color prefixes the base color's code with the first letter
        of each qualifying word ("Nautical Blue" -> "N" + "BLU" = "NBLU").
        Anything not in the table falls back to the first letter of each word,
        padded/truncated to 4 characters, so an unlisted color never breaks -
        it just doesn't get a hand-tuned abbreviation.
        """
        if not color:
            return ""
        words = color.strip().lower().split()
        if not words:
            return ""

        base = words[-1]
        if base in _COLOR_CODES:
            code = _COLOR_CODES[base]
            if len(words) == 1:
                return code
            qualifiers = "".join(w[0] for w in words[:-1]).upper()
            return (qualifiers + code)[:4]

        letters = "".join(w[0] for w in words).upper()
        return letters[:4] if len(letters) >= 3 else (letters + "XXXX")[:4]

    # ---- billing: state / city / company -------------------------------

    def _abbreviate_state(self, state: str | None) -> str:
        if not state:
            return ""
        key = state.strip().lower()
        if key in _STATE_CODES:
            return _STATE_CODES[key]
        return _letters_only(state)[:2].upper()

    def _abbreviate_city(self, city: str | None) -> str:
        """First 3 letters, uppercase. This is a simple, predictable rule, not a
        curated list of known city codes - add a lookup table here (mirroring
        _STATE_CODES) if specific cities need a non-obvious abbreviation."""
        return _letters_only(city)[:3].upper()

    def _abbreviate_company(self, company_name: str | None) -> str:
        """First letter of each significant word, up to 4 initials - legal-entity
        suffixes (Pvt/Private/Ltd/Limited/LLP/Inc/Co) are skipped since they
        describe every company and would crowd out the actual name."""
        if not company_name:
            return ""
        words = [w for w in _words(company_name) if w.lower() not in _COMPANY_SUFFIXES]
        return "".join(w[0].upper() for w in words[:4])
