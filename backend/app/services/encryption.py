import hashlib
import hmac
import re

from cryptography.fernet import Fernet, InvalidToken

from app.config import settings

_fernet = Fernet(settings.card_encryption_key.encode())

# Amex (15) through the longest common PANs (19).
PAN_LENGTH_RANGE = range(12, 20)
_ALPHA_PREFIX = re.compile(r"^[A-Za-z]+")


def clean_card_number(value: str) -> str:
    """Strips whitespace/hyphens and a leading letter prefix some source files or scripts
    prepend to a long card number purely to stop Excel re-encoding it as scientific
    notation or dropping digits (e.g. "C6083600300003070", really "6083600300003070") -
    never part of the real number. The SAME physical card entered once with that prefix
    and once without it would otherwise encrypt/fingerprint as two different numbers,
    creating a duplicate card record for what's really one. Only commits to stripping the
    prefix when what remains is itself a clean, full-length PAN - a genuinely different
    kind of value (not a card number at all) passes through unchanged."""
    no_formatting = value.strip().replace(" ", "").replace("-", "")
    if no_formatting.isdigit() and len(no_formatting) in PAN_LENGTH_RANGE:
        return no_formatting
    without_prefix = _ALPHA_PREFIX.sub("", no_formatting)
    if without_prefix.isdigit() and len(without_prefix) in PAN_LENGTH_RANGE:
        return without_prefix
    return no_formatting


def encrypt_card_number(card_number: str) -> bytes:
    return _fernet.encrypt(card_number.encode())


def decrypt_card_number(card_number_enc: bytes) -> str:
    try:
        return _fernet.decrypt(card_number_enc).decode()
    except InvalidToken as exc:
        raise ValueError("Card number could not be decrypted - wrong key or corrupted data") from exc


def fingerprint_card_number(card_number: str) -> str:
    """A deterministic, non-reversible fingerprint used to detect 'have we already
    stored this card number' during import without ever comparing or storing plaintext
    for that purpose - Fernet encryption is intentionally non-deterministic (two
    encryptions of the same number produce different ciphertext), so it can't be used
    for lookups. This is the standard pattern (cf. Stripe's card fingerprint)."""
    return hmac.new(settings.card_encryption_key.encode(), card_number.encode(), hashlib.sha256).hexdigest()
