"""Turns the human-readable values in an uploaded Excel row (a model name, a GST name,
an employee's name, ...) into the foreign keys ordering_data actually stores.

Product master data (models, variants) must already exist - these are curated through the
Master Data screens, not created implicitly by an import. Billing parties (GST), Platform
Accounts, and Payment Cards are the exceptions: new GST buyers, new platform logins, and
(especially) newly-generated virtual cards show up constantly in real order files, so an
unseen one is created automatically instead of blocking the row or requiring a separate
bulk-import step first.

Payment cards created this way get ONLY a label - never a card number. The import column
is a reference/label the business already uses for the card, not the PAN; the actual
number, if it's ever recorded at all, is still only ever entered directly in the app
(Master Data > Payment Cards), where it's encrypted - never through a spreadsheet.
"""

import contextvars
import functools
import re

from sqlalchemy.orm import Session

from app.models.funds import Bank, Company
from app.models.lookups import BillingParty, CustomerType, OrderStatus, PaymentMethod
from app.models.payment_card import PaymentCard
from app.models.platform import OrderingPlatform, PlatformAccount
from app.models.product import ProductModel, ProductVariant
from app.models.user import User
from app.services.encryption import PAN_LENGTH_RANGE, clean_card_number, encrypt_card_number, fingerprint_card_number


def _memoize_per_session(func):
    """Caches a strict master-data lookup for the lifetime of the Session (one request).
    An import resolves the same handful of platforms/variants/statuses/employees once per
    row, which used to be one SQL round-trip per cell (O(rows x columns) queries); with
    this it is one per DISTINCT value. Only successful results are cached, and only for
    read-only lookups - the get-or-create resolvers below are deliberately not wrapped,
    since a cached miss would hide a row created earlier in the same import."""

    @functools.wraps(func)
    def wrapper(db: Session, *args):
        cache = db.info.setdefault("lookup_cache", {})
        key = (func.__name__, *(a.strip().lower() if isinstance(a, str) else a for a in args))
        if key not in cache:
            cache[key] = func(db, *args)
        return cache[key]

    return wrapper


@_memoize_per_session
def resolve_platform_by_name(db: Session, name: str) -> int:
    platform = db.query(OrderingPlatform).filter(OrderingPlatform.platform_name.ilike(name.strip())).first()
    if platform is None:
        raise ValueError(f"Unknown platform '{name}' - add it under Master Data > Platforms first")
    return platform.platform_id


def resolve_or_create_platform_account(
    db: Session,
    platform_id: int,
    account_identifier: str | None,
    phone_number: str | None = None,
    create: bool = True,
) -> int | None:
    """create=False only looks up (used during import preview, which must have no side
    effects); create=True (the default, used at confirm time) creates the account if new.
    `phone_number` is only applied when actually creating a new account, never patched onto
    an existing one - not every platform ID has one, and an import shouldn't silently
    overwrite a phone number set by hand."""
    if not account_identifier:
        return None
    account = (
        db.query(PlatformAccount)
        .filter(PlatformAccount.platform_id == platform_id, PlatformAccount.account_identifier == account_identifier)
        .first()
    )
    if account:
        return account.account_id
    if not create:
        return None
    account = PlatformAccount(platform_id=platform_id, account_identifier=account_identifier, phone_number=phone_number)
    db.add(account)
    db.flush()
    return account.account_id


@_memoize_per_session
def resolve_variant(db: Session, model_name: str, variant_spec: str, color: str) -> int:
    variant = (
        db.query(ProductVariant)
        .join(ProductModel, ProductVariant.model_id == ProductModel.model_id)
        .filter(
            ProductModel.model_name.ilike(model_name.strip()),
            ProductVariant.variant_spec.ilike(variant_spec.strip()),
            ProductVariant.color.ilike(color.strip()),
        )
        .first()
    )
    if variant is None:
        raise ValueError(
            f"No product variant matches Model='{model_name}', Variant='{variant_spec}', Color='{color}' - "
            "add it under Master Data > Variants first"
        )
    return variant.variant_id


@_memoize_per_session
def resolve_variant_by_code(db: Session, code: str) -> int:
    """The single-column alternative to matching Model+Variant+Color by text - every
    variant gets a short code (product_variant.sku) on creation specifically so the
    Ordering team can write one value instead of three that all have to match exactly."""
    variant = db.query(ProductVariant).filter(ProductVariant.sku.ilike(code.strip())).first()
    if variant is None:
        raise ValueError(f"No product variant matches Code='{code}' - check Master Data > Variants")
    return variant.variant_id


def resolve_or_create_billing_party(
    db: Session, gst_no: str | None, gst_name: str | None, create: bool = True
) -> int | None:
    """create=False only looks up (used during import preview, which must have no side
    effects); create=True (the default, used at confirm time) creates the party if it's new."""
    if not gst_no and not gst_name:
        return None
    if gst_no:
        existing = db.query(BillingParty).filter(BillingParty.gst_no == gst_no).first()
        if existing:
            return existing.billing_party_id
    if not create:
        return None
    party = BillingParty(gst_no=gst_no or None, gst_name=gst_name or gst_no)
    db.add(party)
    db.flush()
    return party.billing_party_id


@_memoize_per_session
def resolve_billing_party_by_code(db: Session, code: str) -> tuple[int, str | None]:
    """The single-column alternative to repeating GST No./GST Name (and Pincode) in every
    row - a code only works for a party that already exists (unlike GST No., a bare code
    carries no real GST details to create a new party from), so this is a strict lookup,
    not a get-or-create. Returns (billing_party_id, pincode) - the party's stored delivery
    pincode, used unless the row gives its own."""
    party = db.query(BillingParty).filter(BillingParty.billing_code.ilike(code.strip())).first()
    if party is None:
        raise ValueError(f"No billing party matches Code='{code}' - check Master Data > Billing Parties")
    return party.billing_party_id, party.pincode


@_memoize_per_session
def resolve_order_status(db: Session, status_name: str) -> int:
    status = db.query(OrderStatus).filter(OrderStatus.status_name.ilike(status_name.strip())).first()
    if status is None:
        raise ValueError(f"Unknown status '{status_name}' - add it under Master Data > Order Statuses first")
    return status.status_id


@_memoize_per_session
def resolve_user_by_name(db: Session, name: str | None) -> int | None:
    if not name:
        return None
    user = db.query(User).filter(User.name.ilike(name.strip())).first()
    if user is None:
        raise ValueError(f"Unknown employee '{name}' in 'Order By' - add them under Users first")
    return user.user_id


@_memoize_per_session
def resolve_payment_method(db: Session, method_name: str | None) -> int | None:
    if not method_name:
        return None
    method = db.query(PaymentMethod).filter(PaymentMethod.method_name.ilike(method_name.strip())).first()
    if method is None:
        raise ValueError(f"Unknown payment method '{method_name}' - add it under Master Data > Payment Methods")
    return method.payment_method_id


@_memoize_per_session
def resolve_bank_by_name(db: Session, name: str | None) -> int | None:
    """Strict lookup, never auto-create - unlike GST parties/platform accounts/cards, Bank
    is a small curated list (see app/models/funds.py) that must be set up under Master
    Data > Banks first, since an import-time typo here would silently misallocate spend
    to a bucket that never reconciles with the real inward deposit."""
    if not name:
        return None
    bank = db.query(Bank).filter(Bank.bank_name.ilike(name.strip())).first()
    if bank is None:
        raise ValueError(f"Unknown bank '{name}' - add it under Master Data > Banks first")
    return bank.bank_id


@_memoize_per_session
def resolve_company_by_name(db: Session, name: str | None) -> int | None:
    """Strict lookup, same reasoning as resolve_bank_by_name - Company must already exist
    under Master Data > Companies."""
    if not name:
        return None
    company = db.query(Company).filter(Company.company_name.ilike(name.strip())).first()
    if company is None:
        raise ValueError(f"Unknown company '{name}' - add it under Master Data > Companies first")
    return company.company_id


@_memoize_per_session
def resolve_customer_type(db: Session, type_name: str | None) -> int | None:
    if not type_name:
        return None
    ct = db.query(CustomerType).filter(CustomerType.customer_type.ilike(type_name.strip())).first()
    if ct is None:
        raise ValueError(f"Unknown customer type '{type_name}' - expected B2B or B2C")
    return ct.customer_type_id


_TRAILING_DIGITS_RE = re.compile(r"(\d{4,})$")


def _looks_like_card_number(value: str) -> bool:
    digits = clean_card_number(value)
    return digits.isdigit() and len(digits) in PAN_LENGTH_RANGE


def _trailing_last5(value: str) -> str | None:
    """The last 5 digits at the very end of a string, when there's a run of 4+ digits there
    to take them from - e.g. "55XXXXXXXX096025" -> "96025", "DASH CURRENT" -> None. Lets a
    partially-masked entry (someone typed X's over the middle of a real number before
    entering it) get the exact same "Card •••• XXXXX" identity as a fully-given one, instead
    of being stored as a second, differently-formatted record for what both really identify
    as the same physical card - the digits it carries are already exposed in plain text
    either way, so there's nothing more sensitive about reading them here than storing them
    verbatim as a label already was."""
    match = _TRAILING_DIGITS_RE.search(value.replace(" ", ""))
    return match.group(1)[-5:] if match else None


def find_card_by_label_or_digits(
    db: Session, label: str | None, bank_id: int | None = None, company_id: int | None = None
) -> tuple[PaymentCard | None, bool]:
    """Strict lookup (never creates) for a source that names an existing card only by digits
    or a plain label - a bank/ledger statement, for instance, which usually shows just the
    last 4 (not this app's own last-5 identity). Returns (card, ambiguous):
      - a trailing run of 5+ digits matches card_last5 exactly, same as everywhere else;
      - a bare run of exactly 4 matches by SUFFIX instead (whatever a bank statement gives),
        which is only unique often enough, not always - ambiguous=True means more than one
        card ends in those 4 digits and the caller needs the 5th to tell them apart;
      - no trailing digits at all falls back to an exact label match (a plain business login
        like "DASH CURRENT").
    `bank_id`/`company_id`, when known, scope the digit match the same way card creation
    already does, so an honest 4-digit coincidence across two unrelated banks/companies
    doesn't read as ambiguous."""
    if not label:
        return None, False
    stripped = label.strip()
    match = _TRAILING_DIGITS_RE.search(stripped.replace(" ", ""))
    if match:
        digits = match.group(1)
        query = db.query(PaymentCard)
        if bank_id:
            query = query.filter(PaymentCard.bank_id == bank_id)
        if company_id:
            query = query.filter(PaymentCard.company_id == company_id)
        if len(digits) >= 5:
            return query.filter(PaymentCard.card_last5 == digits[-5:]).first(), False
        matches = query.filter(PaymentCard.card_last5.like(f"%{digits}")).all()
        if len(matches) == 1:
            return matches[0], False
        return None, len(matches) > 1
    return db.query(PaymentCard).filter(PaymentCard.card_label.ilike(stripped)).first(), False


_new_parent_warnings: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "new_parent_warnings", default=None
)


def begin_new_parent_warnings() -> list[str]:
    """Collect 'new parent card' warnings for the rest of this request. Order and card
    imports call this before creating cards, then return the list to the screen."""
    found: list[str] = []
    _new_parent_warnings.set(found)
    return found


def _warn_new_parent(card: PaymentCard) -> None:
    found = _new_parent_warnings.get()
    if found is None or card.parent_card_id is not None:
        return
    if card.card_last5:
        message = f"New parent card is added with card number {card.card_last5}"
    else:
        message = f"New parent card is added: {card.card_label or 'unnamed card'}"
    if message not in found:
        found.append(message)


def existing_parent_card(
    db: Session, last5: str | None, bank_id: int | None, company_id: int | None
) -> PaymentCard | None:
    """One parent per company + last 5. A second parent with that same last 5 in the
    same company is the same card, whichever bank the new row names. `bank_id` is
    accepted so existing callers keep working; it is not part of the match."""
    del bank_id
    if not last5 or company_id is None:
        return None
    return (
        db.query(PaymentCard)
        .filter(
            PaymentCard.parent_card_id.is_(None),
            PaymentCard.card_last5 == last5,
            PaymentCard.company_id == company_id,
        )
        .order_by(PaymentCard.card_id)
        .first()
    )


def _reuse_parent(db: Session, parent: PaymentCard, digits: str | None = None) -> int:
    """Keep the parent that is already on file. A full number is stored on it only when
    that parent does not have one yet and no other card already owns that number."""
    if digits and not parent.card_fingerprint:
        fingerprint = fingerprint_card_number(digits)
        taken = db.query(PaymentCard.card_id).filter(PaymentCard.card_fingerprint == fingerprint).first()
        if taken is None:
            parent.card_number_enc = encrypt_card_number(digits)
            parent.card_fingerprint = fingerprint
            parent.card_last5 = digits[-5:]
            if not parent.card_label:
                parent.card_label = f"Card •••• {parent.card_last5}"
            db.flush()
    return parent.card_id


def resolve_or_create_card(
    db: Session,
    label: str | None,
    parent_card_id: int | None = None,
    bank_id: int | None = None,
    company_id: int | None = None,
    create: bool = True,
) -> int | None:
    """create=False only looks up (used during import preview, which must have no side
    effects); create=True (the default, used at confirm time) creates the card if new.
    `parent_card_id`, `bank_id` and `company_id` are only applied when actually creating a
    new card, never patched onto an existing one, so an import can never silently rewrite a
    card's parent relationship, bank, or company set up by hand. If `bank_id`/`company_id`
    aren't given and the new card has a parent, it inherits the parent's - a virtual
    (child) card belongs to the same bank/company as the physical card it's spawned from.

    Every card ends up presented the ONE same way - "Card •••• XXXXX" (last 5 digits) -
    regardless of how it was entered, via whichever of these three paths actually applies:
      1. A full real card/account number (all digits, a real PAN length) - encrypted and
         fingerprinted, matched globally by that fingerprint (the strongest identifier there
         is - a full number can't collide).
      2. Anything else that still ends in a run of digits - a partially-masked entry (e.g.
         "55XXXXXXXX096025"), a number with extra formatting, etc. No number was ever given
         to encrypt, so this matches by last-5 instead - a weaker identifier (100,000
         possibilities, not effectively infinite), so it's scoped to the same Bank/Company
         when known, to keep an honest coincidence from merging two unrelated cards.
      3. No identifiable digits at all (e.g. "DASH CURRENT") - the one remaining case where a
         card is genuinely known only by a plain business label, matched/created as such.
    """
    if not label:
        return None
    stripped = label.strip()
    inherited_bank_id, inherited_company_id = _parent_fund_fields(db, parent_card_id)
    scoped_bank_id = bank_id or inherited_bank_id
    scoped_company_id = company_id or inherited_company_id

    if _looks_like_card_number(stripped):
        digits = clean_card_number(stripped)
        fingerprint = fingerprint_card_number(digits)
        card = db.query(PaymentCard).filter(PaymentCard.card_fingerprint == fingerprint).first()
        if card:
            return card.card_id
        last5 = digits[-5:]
        if parent_card_id is None:
            existing = existing_parent_card(db, last5, scoped_bank_id, scoped_company_id)
            if existing is not None:
                if not create:
                    return existing.card_id
                return _reuse_parent(db, existing, digits)
        else:
            child_query = db.query(PaymentCard).filter(
                PaymentCard.parent_card_id == parent_card_id,
                PaymentCard.card_last5 == last5,
            )
            if scoped_bank_id is not None:
                child_query = child_query.filter(PaymentCard.bank_id == scoped_bank_id)
            if scoped_company_id is not None:
                child_query = child_query.filter(PaymentCard.company_id == scoped_company_id)
            existing_child = child_query.order_by(PaymentCard.card_id).first()
            if existing_child is not None:
                if not create:
                    return existing_child.card_id
                return _reuse_parent(db, existing_child, digits)
        if scoped_company_id is not None:
            same_company = (
                db.query(PaymentCard)
                .filter(PaymentCard.company_id == scoped_company_id, PaymentCard.card_last5 == last5)
                .order_by(PaymentCard.parent_card_id.asc().nullsfirst(), PaymentCard.card_id)
                .first()
            )
            if same_company is not None:
                if not create:
                    return same_company.card_id
                return _reuse_parent(db, same_company, digits)
        if not create:
            return None
        card = PaymentCard(
            card_label=f"Card •••• {last5}",
            card_last5=last5,
            card_number_enc=encrypt_card_number(digits),
            card_fingerprint=fingerprint,
            parent_card_id=parent_card_id,
            bank_id=scoped_bank_id,
            company_id=scoped_company_id,
        )
        db.add(card)
        db.flush()
        _warn_new_parent(card)
        return card.card_id

    last5 = _trailing_last5(stripped)
    if last5:
        if parent_card_id is None:
            existing = existing_parent_card(db, last5, scoped_bank_id, scoped_company_id)
            if existing is not None:
                return existing.card_id
        query = db.query(PaymentCard).filter(PaymentCard.card_last5 == last5)
        if scoped_company_id:
            query = query.filter(PaymentCard.company_id == scoped_company_id)
        elif scoped_bank_id:
            query = query.filter(PaymentCard.bank_id == scoped_bank_id)
        card = query.order_by(PaymentCard.parent_card_id.asc().nullsfirst(), PaymentCard.card_id).first()
        if card:
            return card.card_id
        if not create:
            return None
        card = PaymentCard(
            card_label=f"Card •••• {last5}",
            card_last5=last5,
            parent_card_id=parent_card_id,
            bank_id=scoped_bank_id,
            company_id=scoped_company_id,
        )
        db.add(card)
        db.flush()
        _warn_new_parent(card)
        return card.card_id

    card = db.query(PaymentCard).filter(PaymentCard.card_label.ilike(stripped)).first()
    if card:
        return card.card_id
    if not create:
        return None
    card = PaymentCard(
        card_label=stripped,
        parent_card_id=parent_card_id,
        bank_id=scoped_bank_id,
        company_id=scoped_company_id,
    )
    db.add(card)
    db.flush()
    _warn_new_parent(card)
    return card.card_id


def _parent_fund_fields(db: Session, parent_card_id: int | None) -> tuple[int | None, int | None]:
    if not parent_card_id:
        return None, None
    parent = db.get(PaymentCard, parent_card_id)
    if parent is None:
        return None, None
    return parent.bank_id, parent.company_id
