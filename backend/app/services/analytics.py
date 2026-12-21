"""Drill-down breakdowns for the dashboard: product hierarchy (Brand > Model > Variant),
GST party (with its pincode) > Model, and payment card spend. Each shares the same
OrderFilters as the rest of the dashboard, so a date range / platform filter narrows
everything consistently.

Every breakdown is a small number of aggregate rows (bounded by distinct products/parties/
cards, not by order volume), not a per-order dump, so building the tree in Python after one
grouped query is simpler than nested SQL and stays cheap at any order count.
"""

import calendar
from datetime import date, timedelta

from sqlalchemy import case, func
from sqlalchemy.orm import Session, aliased

from app.models.funds import Bank, Company, InwardFund
from app.models.lookups import BillingParty, OrderStatus, PaymentMethod
from app.models.ordering_data import OrderingData
from app.models.payment_card import PaymentCard
from app.models.platform import OrderingPlatform
from app.models.product import Brand, ProductModel, ProductVariant
from app.models.user import User
from app.services.orders import OrderFilters, apply_filters, base_query

DELIVERED_STATUS = "Delivered"

NO_GST_LABEL = "No GST / B2C"
NO_CARD_LABEL = "No Card Recorded"
# Non-Card payment modes (ONI, RTGS, COD, Other) can still optionally tag a PaymentCard row
# to identify which login/account a deposit or order went through (see InwardFund.card_id's
# docstring), but that entity isn't a physical card there - it's a user/login identity, so
# the empty-state label reads accordingly rather than talking about a "Card" that was never
# part of this payment mode in the first place.
NO_USER_LABEL = "No User Name Recorded"


def _no_entity_label(method_name: str) -> str:
    return NO_CARD_LABEL if method_name == "Card" else NO_USER_LABEL


def _drop_empty_leaves(children: list[dict], fields: tuple[str, ...]) -> list[dict]:
    """Drops a card/user-name leaf that's exactly zero on every one of `fields` - e.g. the
    "No Card/User Name Recorded" catch-all when literally every transaction in this bucket
    has always had a real card/login attached, so it's permanently empty, not just quiet
    this period. Only ever drops a leaf that's zero in THIS view specifically - a card with
    real activity in a different month still shows normally there, since this is re-run
    per view rather than computed once globally."""
    return [c for c in children if any(c[f] != 0 for f in fields)]


def _new_node(label: str, **extra) -> dict:
    return {"label": label, "quantity": 0, "total_amount": 0.0, "order_count": 0, "children": [], **extra}


def _fund_node(label: str, **extra) -> dict:
    return {"label": label, "inward": 0.0, "consumed": 0.0, "refunded": 0.0, "balance": 0.0, "children": [], **extra}


def _statement_node(label: str, **extra) -> dict:
    return {
        "label": label, "opening": 0.0, "inward": 0.0, "consumed": 0.0, "refunded": 0.0, "closing": 0.0,
        "children": [], **extra,
    }


def _month_bounds_inclusive(month: str) -> tuple[date, date]:
    """'2026-09' -> (2026-09-01, 2026-09-30): the calendar month's first and LAST day, both
    inclusive - matches _fund_cells' inclusive date_from/date_to filters (unlike
    reports.py's _month_bounds, which is a half-open range for a plain `>= / <` filter)."""
    try:
        year_s, month_s = month.split("-")
        year, mon = int(year_s), int(month_s)
    except (ValueError, AttributeError) as exc:
        raise ValueError(f"month must look like 2026-09, got '{month}'") from exc
    last_day = calendar.monthrange(year, mon)[1]
    return date(year, mon, 1), date(year, mon, last_day)


def product_breakdown(db: Session, filters: OrderFilters) -> list[dict]:
    # The leaf (Variant) grouping is already an exact Order ID count on its own - the same
    # Order ID can't appear twice for the SAME variant (UniqueConstraint(order_id, variant_id)
    # on OrderingData) - but a single order that places two different variants (the real
    # scenario this supports: one Order ID, two phones) would be double-counted if Brand/Model
    # totals were just summed from their children in Python, since that one order shows up in
    # two different leaf rows. So Brand and Model totals are each their own COUNT(DISTINCT
    # order_id) query, grouped at that level directly, not a sum of their children.
    rows = (
        apply_filters(base_query(db), filters)
        .with_entities(
            Brand.brand_id,
            Brand.brand_name,
            ProductModel.model_id,
            ProductModel.model_name,
            ProductVariant.variant_spec,
            ProductVariant.color,
            func.sum(OrderingData.quantity),
            func.sum(OrderingData.total_amount),
            func.count(OrderingData.ordering_id),
        )
        .group_by(
            Brand.brand_id, Brand.brand_name, ProductModel.model_id, ProductModel.model_name,
            ProductVariant.variant_spec, ProductVariant.color,
        )
        .all()
    )
    brand_order_counts = dict(
        apply_filters(base_query(db), filters)
        .with_entities(Brand.brand_name, func.count(func.distinct(OrderingData.order_id)))
        .group_by(Brand.brand_name)
        .all()
    )
    model_order_counts = {
        (brand_name, model_name): cnt
        for brand_name, model_name, cnt in (
            apply_filters(base_query(db), filters)
            .with_entities(Brand.brand_name, ProductModel.model_name, func.count(func.distinct(OrderingData.order_id)))
            .group_by(Brand.brand_name, ProductModel.model_name)
            .all()
        )
    }

    brands: dict[str, dict] = {}
    models: dict[tuple[str, str], dict] = {}
    for brand_id, brand_name, model_id, model_name, spec, color, qty, amt, cnt in rows:
        brand = brands.setdefault(brand_name, _new_node(brand_name, brand_id=brand_id))
        brand["quantity"] += qty
        brand["total_amount"] += float(amt)
        brand["order_count"] = brand_order_counts.get(brand_name, 0)

        model_key = (brand_name, model_name)
        model = models.get(model_key)
        if model is None:
            model = _new_node(model_name, model_id=model_id, brand_id=brand_id)
            models[model_key] = model
            brand["children"].append(model)
        model["quantity"] += qty
        model["total_amount"] += float(amt)
        model["order_count"] = model_order_counts.get(model_key, 0)
        model["children"].append(
            {"label": f"{spec} / {color}", "quantity": qty, "total_amount": float(amt), "order_count": cnt}
        )

    for brand in brands.values():
        for model in brand["children"]:
            model["children"].sort(key=lambda v: -v["total_amount"])
        brand["children"].sort(key=lambda m: -m["total_amount"])
    return sorted(brands.values(), key=lambda b: -b["total_amount"])


def gst_breakdown(db: Session, filters: OrderFilters) -> list[dict]:
    # Grouped by billing_party_id - the actual unique GST registration - NOT by gst_name text.
    # A real business can have several GST registrations (different states, different GST
    # Nos) filed under the exact same company name (confirmed in this data: one company name
    # had 6 different GST Nos, one per state) - grouping by name alone silently merged all of
    # them into a single row and showed only one of their pincodes, hiding the rest. Each
    # party's OWN pincode (its stored registration pincode) is shown as a chip; the actual
    # DELIVERY pincodes used on its orders (which can differ order-to-order even under one
    # GST No - see migrate_add_company_gst.sql / the GST-Name/No/Pincode import columns) are
    # listed separately below that, since those two are genuinely different things.
    #
    # A single order can place two different Models for the same GST party (or even two
    # variants of the SAME model, which land in the same leaf row here since this only
    # groups by model, not variant) - so both the leaf (party, model) and the party rollup
    # use their own COUNT(DISTINCT order_id), never a Python sum of child rows.
    query = apply_filters(base_query(db), filters).outerjoin(
        BillingParty, OrderingData.billing_party_id == BillingParty.billing_party_id
    )
    rows = query.with_entities(
        BillingParty.billing_party_id,
        BillingParty.gst_name,
        BillingParty.gst_no,
        BillingParty.billing_code,
        BillingParty.pincode,
        OrderingData.pincode,
        ProductModel.model_name,
        func.sum(OrderingData.quantity),
        func.sum(OrderingData.total_amount),
        func.count(func.distinct(OrderingData.order_id)),
    ).group_by(
        BillingParty.billing_party_id,
        BillingParty.gst_name,
        BillingParty.gst_no,
        BillingParty.billing_code,
        BillingParty.pincode,
        OrderingData.pincode,
        ProductModel.model_name,
    ).all()
    party_order_counts = dict(
        apply_filters(base_query(db), filters)
        .outerjoin(BillingParty, OrderingData.billing_party_id == BillingParty.billing_party_id)
        .with_entities(BillingParty.billing_party_id, func.count(func.distinct(OrderingData.order_id)))
        .group_by(BillingParty.billing_party_id)
        .all()
    )

    parties: dict[int | None, dict] = {}
    party_delivery_pincodes: dict[int | None, set] = {}
    for party_id, gst_name, gst_no, code, party_pincode, order_pincode, model_name, qty, amt, cnt in rows:
        party = parties.get(party_id)
        if party is None:
            party = _new_node(gst_name or NO_GST_LABEL, gst_no=gst_no, billing_code=code, pincode=party_pincode)
            parties[party_id] = party
            party_delivery_pincodes[party_id] = set()
        if order_pincode:
            party_delivery_pincodes[party_id].add(order_pincode)
        party["quantity"] += qty
        party["total_amount"] += float(amt)
        party["order_count"] = party_order_counts.get(party_id, 0)
        # Model rows for the same party can repeat here (once per distinct order pincode) -
        # merge them instead of appending a duplicate model line.
        existing_model = next((m for m in party["children"] if m["label"] == model_name), None)
        if existing_model is None:
            party["children"].append({"label": model_name, "quantity": qty, "total_amount": float(amt), "order_count": cnt})
        else:
            existing_model["quantity"] += qty
            existing_model["total_amount"] += float(amt)
            existing_model["order_count"] += cnt

    for party_id, party in parties.items():
        pins = sorted(party_delivery_pincodes.get(party_id, set()))
        # Only worth calling out separately when delivery pincodes actually diverge from the
        # party's own stored one - otherwise it's just noise repeating the same chip.
        others = [p for p in pins if p != party["pincode"]]
        if others:
            party["delivery_pincodes"] = ", ".join(pins)
        party["children"].sort(key=lambda m: -m["total_amount"])
    return sorted(parties.values(), key=lambda p: -p["total_amount"])


def employee_breakdown(db: Session, filters: OrderFilters) -> list[dict]:
    """Person (Ordered By) > Status - how many Order IDs and how much quantity each person
    has placed. order_count is a genuine distinct Order ID count, not a line-item count - a
    multi-item order (one Order ID, two products) still counts as ONE order, both at the
    per-status leaf (COUNT(DISTINCT order_id), since two products from the same order can
    share the same person+status) and at the person rollup (its own query, grouped by person
    only, rather than a Python sum of its status children - the same order could in principle
    show up under two different statuses if its line items diverge). Ranked by order_count
    (who's placed the most orders), not amount, since that's what was actually asked for;
    drilling into a person shows their own Placed/Delivered/Cancelled/... split."""
    query = apply_filters(base_query(db), filters).join(User, OrderingData.ordered_by == User.user_id).join(
        OrderStatus, OrderingData.order_status_id == OrderStatus.status_id
    )
    rows = query.with_entities(
        User.user_id,
        User.name,
        OrderStatus.status_name,
        func.sum(OrderingData.quantity),
        func.sum(OrderingData.total_amount),
        func.count(func.distinct(OrderingData.order_id)),
    ).group_by(User.user_id, User.name, OrderStatus.status_name).all()
    person_order_counts = dict(
        apply_filters(base_query(db), filters)
        .join(User, OrderingData.ordered_by == User.user_id)
        .with_entities(User.user_id, func.count(func.distinct(OrderingData.order_id)))
        .group_by(User.user_id)
        .all()
    )

    people: dict[int, dict] = {}
    for user_id, name, status_name, qty, amt, cnt in rows:
        person = people.get(user_id)
        if person is None:
            person = _new_node(name)
            people[user_id] = person
        person["quantity"] += qty
        person["total_amount"] += float(amt)
        person["order_count"] = person_order_counts.get(user_id, 0)
        person["children"].append(
            {"label": status_name, "quantity": qty, "total_amount": float(amt), "order_count": cnt, "children": []}
        )

    for person in people.values():
        person["children"].sort(key=lambda s: -s["order_count"])
    return sorted(people.values(), key=lambda p: -p["order_count"])


NO_BANK_LABEL = "No Bank Recorded"


def card_breakdown(db: Session, filters: OrderFilters) -> list[dict]:
    """Bank > Parent Card > Child Card - a parent card's own row already rolls up every
    child spent against it (so its number is the bank's true exposure on that physical
    card, not just what was charged directly to it), and a bank's row rolls up every parent
    under it. Grouped by the PARENT's bank, not each child's own - a virtual/child card
    normally inherits its parent's bank (see resolve_or_create_card), and even on the rare
    row where it doesn't, the money still came out of the parent's physical account, which
    is the bucket that actually matters here.

    order_count at every level is its own COUNT(DISTINCT order_id) query rather than a
    Python sum of child rows - a single order (one Order ID, two products) could in
    principle touch two different child cards, or a card directly and one of its own
    children, and summing would double-count that one order."""
    ParentCard = aliased(PaymentCard)
    OwnBank = aliased(Bank)
    GroupBank = aliased(Bank)
    query = (
        apply_filters(base_query(db), filters)
        .outerjoin(PaymentCard, OrderingData.card_id == PaymentCard.card_id)
        .outerjoin(ParentCard, PaymentCard.parent_card_id == ParentCard.card_id)
        .outerjoin(OwnBank, PaymentCard.bank_id == OwnBank.bank_id)
        .outerjoin(GroupBank, func.coalesce(ParentCard.bank_id, PaymentCard.bank_id) == GroupBank.bank_id)
        .outerjoin(Company, PaymentCard.company_id == Company.company_id)
    )
    rows = query.with_entities(
        PaymentCard.card_id,
        PaymentCard.card_label,
        OwnBank.bank_name,
        Company.company_name,
        PaymentCard.parent_card_id,
        ParentCard.card_label,
        GroupBank.bank_name,
        func.sum(OrderingData.quantity),
        func.sum(OrderingData.total_amount),
        func.count(func.distinct(OrderingData.order_id)),
    ).group_by(
        PaymentCard.card_id,
        PaymentCard.card_label,
        OwnBank.bank_name,
        Company.company_name,
        PaymentCard.parent_card_id,
        ParentCard.card_label,
        GroupBank.bank_name,
    ).all()

    # "Effective parent" - a child rolls up into its own parent_card_id; a card with no
    # parent rolls up into itself. Matches the grouping pass 1/2 below use to place nodes.
    effective_parent = func.coalesce(PaymentCard.parent_card_id, PaymentCard.card_id)
    parent_order_counts = dict(
        apply_filters(base_query(db), filters)
        .outerjoin(PaymentCard, OrderingData.card_id == PaymentCard.card_id)
        .with_entities(effective_parent, func.count(func.distinct(OrderingData.order_id)))
        .group_by(effective_parent)
        .all()
    )
    group_bank_expr = func.coalesce(ParentCard.bank_id, PaymentCard.bank_id)
    bank_order_counts_by_id = dict(
        apply_filters(base_query(db), filters)
        .outerjoin(PaymentCard, OrderingData.card_id == PaymentCard.card_id)
        .outerjoin(ParentCard, PaymentCard.parent_card_id == ParentCard.card_id)
        .with_entities(group_bank_expr, func.count(func.distinct(OrderingData.order_id)))
        .group_by(group_bank_expr)
        .all()
    )
    bank_id_to_name = dict(db.query(Bank.bank_id, Bank.bank_name).all())
    bank_order_counts = {
        (bank_id_to_name.get(bid) or NO_BANK_LABEL): cnt for bid, cnt in bank_order_counts_by_id.items()
    }

    banks: dict[str, dict] = {}
    parents: dict[int, dict] = {}

    # Pass 1: every card that IS a parent (no parent_id of its own) - a physical card, used
    # directly or not, gets its own node under its bank.
    for card_id, label, own_bank, company_name, parent_id, _parent_label, group_bank, qty, amt, cnt in rows:
        if parent_id is not None:
            continue
        bank_node = banks.setdefault(group_bank or NO_BANK_LABEL, _new_node(group_bank or NO_BANK_LABEL))
        parent_node = _new_node(
            label or NO_CARD_LABEL, bank_name=own_bank, company_name=company_name, card_type="Parent"
        )
        parent_node["quantity"] += int(qty or 0)
        parent_node["total_amount"] += float(amt or 0)
        parent_node["order_count"] = parent_order_counts.get(card_id, 0)
        bank_node["children"].append(parent_node)
        if card_id is not None:
            parents[card_id] = parent_node

    # Pass 2: every child card rolls its own totals up into its parent's node - creating that
    # parent's node now, under the child's own group-bank, if the parent was never itself
    # used directly on an order (so pass 1 never created it).
    for card_id, label, own_bank, company_name, parent_id, parent_label, group_bank, qty, amt, cnt in rows:
        if parent_id is None:
            continue
        parent_node = parents.get(parent_id)
        if parent_node is None:
            bank_node = banks.setdefault(group_bank or NO_BANK_LABEL, _new_node(group_bank or NO_BANK_LABEL))
            parent_node = _new_node(parent_label or NO_CARD_LABEL, card_type="Parent")
            bank_node["children"].append(parent_node)
            parents[parent_id] = parent_node
        child_qty, child_amt, child_cnt = int(qty or 0), float(amt or 0), cnt or 0
        parent_node["children"].append(
            {
                "label": label or NO_CARD_LABEL,
                "bank_name": own_bank,
                "company_name": company_name,
                "card_type": "Child",
                "quantity": child_qty,
                "total_amount": child_amt,
                "order_count": child_cnt,
                "children": [],
            }
        )
        parent_node["quantity"] += child_qty
        parent_node["total_amount"] += child_amt
        parent_node["order_count"] = parent_order_counts.get(parent_id, 0)

    for bank_name, bank_node in banks.items():
        bank_node["children"].sort(key=lambda p: -p["total_amount"])
        bank_node["order_count"] = bank_order_counts.get(bank_name, 0)
        for parent_node in bank_node["children"]:
            parent_node["children"].sort(key=lambda c: -c["total_amount"])
            bank_node["quantity"] += parent_node["quantity"]
            bank_node["total_amount"] += parent_node["total_amount"]

    return sorted(banks.values(), key=lambda b: -b["total_amount"])


# All three mean the same thing for money purposes - the business gets the payment back, so
# none of them should count as a real draw on the bank/card balance. Cancelled is caught
# before the product ever ships; Returned is caught after it's delivered and sent back;
# Refunded is the same outcome recorded directly (e.g. from a Status Update upload) without
# necessarily going through a Returned step first - different fulfillment paths, identical
# financial outcome.
REFUNDED_STATUSES = ("Cancelled", "Returned", "Refunded")


def _fund_cells(
    db: Session, date_from: date | None = None, date_to: date | None = None, order_source: str | None = None
) -> dict:
    """The flat, per-(Company, Bank, Payment Mode, effective-parent-Card) totals that both
    fund_balance_breakdown (a single point-in-time balance) and monthly_fund_statement
    (Opening/Inward/Consumed/Closing for one month) are built from - shared so the two never
    compute "how much was deposited/spent in this bucket" two different ways. `date_from`/
    `date_to` bound both ledgers the same way (inclusive); either or both may be omitted for
    an open-ended range - `fund_balance_breakdown`'s "as of" balance is just `date_to` alone
    (all-time up to a cutoff), while a month's movement is `date_from`/`date_to` together.

    A Cancelled or Returned order (REFUNDED_STATUSES) is excluded from `consumed` entirely -
    confirmed with the business that either one's payment is always refunded back, so its
    net effect on the real bank balance is zero; its amount is still surfaced separately as
    `refunded`, purely informational (never subtracted a second time), so "why did my
    balance move more than inward-minus-consumed" always has a visible answer.

    `order_source` (e.g. "Manual"/"Automation"), when given, narrows `consumed`/`refunded`
    to orders placed through that source only - `inward` (InwardFund, a deposit) has no such
    concept at all and is always the full, unfiltered total regardless. A "balance" computed
    while this filter is active is therefore not a true isolated balance for that source - it
    reads as "this source's spend against the full deposited total" - see fund_balance_breakdown.
    """
    CardUsed = aliased(PaymentCard)
    CardParent = aliased(PaymentCard)
    CardCompany = aliased(Company)
    CardBank = aliased(Bank)
    ParentCompany = aliased(Company)
    ParentBank = aliased(Bank)
    effective_parent_id = func.coalesce(CardUsed.parent_card_id, CardUsed.card_id)
    effective_parent_label = case(
        (CardUsed.parent_card_id.isnot(None), CardParent.card_label), else_=CardUsed.card_label
    )
    # Pooling is a Parent Card's own choice (see PaymentCard.is_floater), never a Child's -
    # always read from whichever row is the EFFECTIVE parent, same as the label above.
    effective_parent_floater = case(
        (CardUsed.parent_card_id.isnot(None), CardParent.is_floater), else_=CardUsed.is_floater
    )
    # A card belongs to one company and bank. Some orders were booked under a different
    # company than the card itself, which split the card into a second row whose inward
    # was 0. Keep the card, its deposit, and its spend together on the card's own company.
    effective_company_id = func.coalesce(
        case((CardUsed.parent_card_id.isnot(None), ParentCompany.company_id), else_=CardCompany.company_id),
        Company.company_id,
    )
    effective_company_name = func.coalesce(
        case((CardUsed.parent_card_id.isnot(None), ParentCompany.company_name), else_=CardCompany.company_name),
        Company.company_name,
    )
    effective_bank_id = func.coalesce(
        case((CardUsed.parent_card_id.isnot(None), ParentBank.bank_id), else_=CardBank.bank_id),
        Bank.bank_id,
    )
    effective_bank_name = func.coalesce(
        case((CardUsed.parent_card_id.isnot(None), ParentBank.bank_name), else_=CardBank.bank_name),
        Bank.bank_name,
    )

    def _grouped(query, date_col, amount_col, card_col):
        if date_from:
            query = query.filter(date_col >= date_from)
        if date_to:
            query = query.filter(date_col <= date_to)
        query = (
            query.outerjoin(CardUsed, card_col == CardUsed.card_id)
            .outerjoin(CardParent, CardUsed.parent_card_id == CardParent.card_id)
            .outerjoin(CardCompany, CardUsed.company_id == CardCompany.company_id)
            .outerjoin(CardBank, CardUsed.bank_id == CardBank.bank_id)
            .outerjoin(ParentCompany, CardParent.company_id == ParentCompany.company_id)
            .outerjoin(ParentBank, CardParent.bank_id == ParentBank.bank_id)
        )
        return query.group_by(
            effective_company_id, effective_company_name, effective_bank_id, effective_bank_name,
            PaymentMethod.payment_method_id, PaymentMethod.method_name,
            effective_parent_id, effective_parent_label, effective_parent_floater,
        ).with_entities(
            effective_company_id, effective_company_name, effective_bank_id, effective_bank_name,
            PaymentMethod.payment_method_id, PaymentMethod.method_name,
            effective_parent_id, effective_parent_label, effective_parent_floater,
            func.sum(amount_col),
        ).all()

    inward_rows = _grouped(
        db.query(InwardFund)
        .join(Company, InwardFund.company_id == Company.company_id)
        .join(Bank, InwardFund.bank_id == Bank.bank_id)
        .join(PaymentMethod, InwardFund.payment_method_id == PaymentMethod.payment_method_id),
        InwardFund.fund_date, InwardFund.amount, InwardFund.card_id,
    )
    consumed_query = (
        db.query(OrderingData)
        .join(Company, OrderingData.company_id == Company.company_id)
        .join(Bank, OrderingData.bank_id == Bank.bank_id)
        .join(PaymentMethod, OrderingData.payment_method_id == PaymentMethod.payment_method_id)
        .join(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .filter(OrderStatus.status_name.notin_(REFUNDED_STATUSES))
    )
    refunded_query = (
        db.query(OrderingData)
        .join(Company, OrderingData.company_id == Company.company_id)
        .join(Bank, OrderingData.bank_id == Bank.bank_id)
        .join(PaymentMethod, OrderingData.payment_method_id == PaymentMethod.payment_method_id)
        .join(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .filter(OrderStatus.status_name.in_(REFUNDED_STATUSES))
    )
    if order_source:
        consumed_query = consumed_query.filter(OrderingData.order_source == order_source)
        refunded_query = refunded_query.filter(OrderingData.order_source == order_source)
    consumed_rows = _grouped(consumed_query, OrderingData.order_date, OrderingData.total_amount, OrderingData.card_id)
    refunded_rows = _grouped(refunded_query, OrderingData.order_date, OrderingData.total_amount, OrderingData.card_id)

    # Cell key always carries the card - for a pooled bank (ICICI) it's dropped again by the
    # caller, when rows are folded into their Payment Mode instead of kept as separate cards.
    cells: dict[tuple[int, int, int, int | None], dict] = {}

    def _cell(cid, cname, bid, bname, pmid, pname, card_id, card_label, is_floater) -> dict:
        key = (cid, bid, pmid, card_id)
        c = cells.get(key)
        if c is None:
            c = {
                "company_id": cid, "company_name": cname, "bank_id": bid, "bank_name": bname,
                "payment_method_id": pmid, "method_name": pname, "card_id": card_id, "card_label": card_label,
                "is_floater": bool(is_floater), "inward": 0.0, "consumed": 0.0, "refunded": 0.0,
            }
            cells[key] = c
        return c

    for cid, cname, bid, bname, pmid, pname, card_id, card_label, is_floater, amt in inward_rows:
        _cell(cid, cname, bid, bname, pmid, pname, card_id, card_label, is_floater)["inward"] += float(amt or 0)
    for cid, cname, bid, bname, pmid, pname, card_id, card_label, is_floater, amt in consumed_rows:
        _cell(cid, cname, bid, bname, pmid, pname, card_id, card_label, is_floater)["consumed"] += float(amt or 0)
    for cid, cname, bid, bname, pmid, pname, card_id, card_label, is_floater, amt in refunded_rows:
        _cell(cid, cname, bid, bname, pmid, pname, card_id, card_label, is_floater)["refunded"] += float(amt or 0)

    return cells


def fund_balance_breakdown(
    db: Session,
    as_of_date: date | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    order_source: str | None = None,
) -> list[dict]:
    """Company > Bank > Payment Mode (> Card) balance tree: deposits (InwardFund) minus what
    ordering has drawn from that exact bucket (OrderingData rows whose company_id/bank_id/
    payment_method_id match). Never a stored running total - always computed from the two
    ledgers directly, so it can't drift out of sync with the orders it reconciles against.
    `date_from` and `date_to` bound both ledgers (inclusive). Either may be omitted.
    `as_of_date` is the older single cutoff and is used as `date_to` when that is not set.
    With neither bound, the result is the all-time balance.

    Pooling ("floater") is a per-Parent-Card choice (see PaymentCard.is_floater), not a
    whole-bank rule - a deposit tagged to one floater Parent Card can fund an order paid on
    any OTHER floater Parent Card of the SAME Bank+Company, while a non-floater card right
    next to it under the same bank stays financially separate. A floater card's Payment Mode
    row still expands into a per-card child, same as any other card, but with Inward/Balance
    forced to 0 there instead of a real (and misleading) per-card share - only
    Consumed/Refunded are real at that level, since every order records its own card
    regardless of pooling. A non-floater card keeps its own money fully separate - a deposit
    against it can only be drawn down by orders on that SAME parent card (its children
    included), so its Payment Mode child row has its OWN real inward/consumed/balance - it
    doesn't quietly borrow from a sibling card's deposit the way a floater card's pool does.
    A child card always rolls up into its parent here (both for its totals AND for whether
    it's pooled - see _fund_cells' effective_parent_floater), same "effective parent" idea
    as card_breakdown.

    `order_source` ("Manual"/"Automation"), when given, is passed straight to _fund_cells -
    see its docstring for why this only ever narrows Consumed/Refunded, never Inward.
    """
    if date_to is None:
        date_to = as_of_date
    cells = _fund_cells(db, date_from=date_from, date_to=date_to, order_source=order_source)
    companies: dict[int, dict] = {}
    banks: dict[tuple[int, int], dict] = {}
    modes: dict[tuple[int, int, int], dict] = {}  # merge point for every bank; card children only kept for non-pooled ones
    for c in cells.values():
        bank_key = (c["company_id"], c["bank_id"])
        bank = banks.get(bank_key)
        if bank is None:
            company = companies.get(c["company_id"])
            if company is None:
                company = _fund_node(c["company_name"], company_id=c["company_id"])
                companies[c["company_id"]] = company
            bank = _fund_node(c["bank_name"], bank_id=c["bank_id"])
            banks[bank_key] = bank
            company["children"].append(bank)

        balance = c["inward"] - c["consumed"]
        pooled = c["is_floater"]
        # Every cell here is still keyed by card, even for a pooled bank - so a Payment Mode
        # node is ALWAYS built as a merge point first (multiple cards folding into one), and
        # only a non-pooled bank then also keeps each card as its own visible child.
        mode_key = (c["company_id"], c["bank_id"], c["payment_method_id"])
        mode = modes.get(mode_key)
        if mode is None:
            mode = {
                "label": c["method_name"], "payment_method_id": c["payment_method_id"],
                "inward": 0.0, "consumed": 0.0, "refunded": 0.0, "balance": 0.0, "children": [],
            }
            modes[mode_key] = mode
            bank["children"].append(mode)
        mode["inward"] += c["inward"]
        mode["consumed"] += c["consumed"]
        mode["refunded"] += c["refunded"]
        mode["balance"] += balance
        # Every bank gets a per-card child row - for a pooled bank (ICICI), Inward/Balance
        # are forced to 0 rather than the card's real share, since deposits there aren't
        # tracked per card and a real number would misleadingly imply they are. Consumed/
        # Refunded are real either way - every order still records exactly which card it
        # was paid on, pooled or not - so utilization-per-card is always meaningful, even
        # though balance-per-card only is for a non-pooled bank. The frontend already
        # collapses a card row with Inward=0 into a utilization-only display, so this reuses
        # that rendering with no changes needed there.
        mode["children"].append(
            {
                "label": c["card_label"] or _no_entity_label(c["method_name"]),
                "card_id": c["card_id"],
                "inward": 0.0 if pooled else c["inward"],
                "consumed": c["consumed"],
                "refunded": c["refunded"],
                "balance": 0.0 if pooled else balance,
            }
        )

        bank["inward"] += c["inward"]
        bank["consumed"] += c["consumed"]
        bank["refunded"] += c["refunded"]
        bank["balance"] += balance
        company = companies[c["company_id"]]
        company["inward"] += c["inward"]
        company["consumed"] += c["consumed"]
        company["refunded"] += c["refunded"]
        company["balance"] += balance

    for company in companies.values():
        for bank in company["children"]:
            for mode in bank["children"]:
                if mode.get("children"):
                    mode["children"] = _drop_empty_leaves(mode["children"], ("inward", "consumed", "refunded", "balance"))
                    mode["children"].sort(key=lambda n: -abs(n["balance"]))
            bank["children"].sort(key=lambda n: -abs(n["balance"]))
        company["children"].sort(key=lambda b: -abs(b["balance"]))
    return sorted(companies.values(), key=lambda c: -abs(c["balance"]))


def monthly_fund_statement(db: Session, month: str, order_source: str | None = None) -> list[dict]:
    """Company > Bank > Payment Mode (> Card) statement for one calendar month: Opening
    Balance, this month's Inward/Consumed/Refunded, and the Closing Balance they produce -
    same pooled-ICICI-vs-per-card shape as fund_balance_breakdown.

    Opening is never stored or rolled forward by a scheduled job - it's always just
    fund_balance_breakdown's own point-in-time balance, evaluated at one cutoff (the last day
    of the PREVIOUS month). That's what makes "next month's opening = this month's closing"
    automatic: a month with zero activity still shows the correct carried-forward opening and
    closing (equal to each other), with nothing to run when a new month starts.

    The very first month a Company/Bank/Card is ever used has no prior day to draw an opening
    balance from - that's exactly what a manually-entered InwardFund row flagged
    is_opening_balance is for (see app/models/funds.py). It's an ordinary deposit dated
    whenever tracking actually began, so it already counts toward Opening for that month
    onward with no special-casing here - the same reason a real bank statement's "brought
    forward" line is just last month's number, not a separate kind of figure.
    """
    month_start, month_end = _month_bounds_inclusive(month)
    opening_cells = _fund_cells(db, date_to=month_start - timedelta(days=1), order_source=order_source)
    period_cells = _fund_cells(db, date_from=month_start, date_to=month_end, order_source=order_source)

    combined: dict[tuple, dict] = {}
    for key in set(opening_cells) | set(period_cells):
        o, p = opening_cells.get(key), period_cells.get(key)
        base = o or p
        opening_balance = (o["inward"] - o["consumed"]) if o else 0.0
        period_inward = p["inward"] if p else 0.0
        period_consumed = p["consumed"] if p else 0.0
        period_refunded = p["refunded"] if p else 0.0
        combined[key] = {
            "company_id": base["company_id"], "company_name": base["company_name"],
            "bank_id": base["bank_id"], "bank_name": base["bank_name"],
            "payment_method_id": base["payment_method_id"], "method_name": base["method_name"],
            "card_id": base["card_id"], "card_label": base["card_label"], "is_floater": base["is_floater"],
            "opening": opening_balance, "inward": period_inward, "consumed": period_consumed,
            "refunded": period_refunded, "closing": opening_balance + period_inward - period_consumed,
        }

    companies: dict[int, dict] = {}
    banks: dict[tuple[int, int], dict] = {}
    modes: dict[tuple[int, int, int], dict] = {}
    for c in combined.values():
        bank_key = (c["company_id"], c["bank_id"])
        bank = banks.get(bank_key)
        if bank is None:
            company = companies.get(c["company_id"])
            if company is None:
                company = _statement_node(c["company_name"], company_id=c["company_id"])
                companies[c["company_id"]] = company
            bank = _statement_node(c["bank_name"], bank_id=c["bank_id"])
            banks[bank_key] = bank
            company["children"].append(bank)

        pooled = c["is_floater"]
        mode_key = (c["company_id"], c["bank_id"], c["payment_method_id"])
        mode = modes.get(mode_key)
        if mode is None:
            mode = _statement_node(c["method_name"], payment_method_id=c["payment_method_id"])
            modes[mode_key] = mode
            bank["children"].append(mode)
        for field in ("opening", "inward", "consumed", "refunded", "closing"):
            mode[field] += c[field]
        # Same reasoning as fund_balance_breakdown: every bank gets a per-card child, with
        # Opening/Closing forced to 0 for a pooled bank since those aren't tracked per card
        # there - Consumed/Refunded stay real, since utilization-per-card is always
        # meaningful regardless of pooling.
        mode["children"].append(
            {
                "label": c["card_label"] or _no_entity_label(c["method_name"]), "card_id": c["card_id"],
                "opening": 0.0 if pooled else c["opening"],
                "inward": 0.0 if pooled else c["inward"],
                "consumed": c["consumed"],
                "refunded": c["refunded"],
                "closing": 0.0 if pooled else c["closing"],
            }
        )

        for field in ("opening", "inward", "consumed", "refunded", "closing"):
            bank[field] += c[field]
        company = companies[c["company_id"]]
        for field in ("opening", "inward", "consumed", "refunded", "closing"):
            company[field] += c[field]

    for company in companies.values():
        for bank in company["children"]:
            for mode in bank["children"]:
                if mode.get("children"):
                    mode["children"] = _drop_empty_leaves(
                        mode["children"], ("opening", "inward", "consumed", "refunded", "closing")
                    )
                    mode["children"].sort(key=lambda n: -abs(n["closing"]))
            bank["children"].sort(key=lambda n: -abs(n["closing"]))
        company["children"].sort(key=lambda b: -abs(b["closing"]))
    return sorted(companies.values(), key=lambda c: -abs(c["closing"]))


def orders_trend(db: Session, filters: OrderFilters) -> list[dict]:
    """One row per calendar day in range: revenue/quantity/order_count, plus a
    status -> count breakdown for that day. Status names come straight from whatever
    Order Statuses actually exist (Master Data > Order Statuses) - never hardcoded - so
    the frontend's per-status toggle only ever offers series that are real for this data.
    Powers both the Revenue Trend chart and the Order Performance chart from one query.

    order_count is COUNT(DISTINCT order_id), both per status (two products from the same
    order share a date+status) and per day overall (its own query, not a Python sum across
    that day's statuses - a multi-item order's lines could in principle diverge in status).
    """
    rows = (
        apply_filters(base_query(db), filters)
        .outerjoin(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .with_entities(
            OrderingData.order_date,
            OrderStatus.status_name,
            func.sum(OrderingData.quantity),
            func.sum(OrderingData.total_amount),
            func.count(func.distinct(OrderingData.order_id)),
        )
        .group_by(OrderingData.order_date, OrderStatus.status_name)
        .all()
    )
    date_order_counts = dict(
        apply_filters(base_query(db), filters)
        .with_entities(OrderingData.order_date, func.count(func.distinct(OrderingData.order_id)))
        .group_by(OrderingData.order_date)
        .all()
    )

    by_date: dict[date, dict] = {}
    for order_date, status_name, qty, amt, cnt in rows:
        point = by_date.setdefault(
            order_date,
            {"date": order_date, "order_count": date_order_counts.get(order_date, 0), "quantity": 0, "revenue": 0.0, "status_counts": {}},
        )
        point["quantity"] += int(qty or 0)
        point["revenue"] += float(amt or 0)
        if status_name:
            point["status_counts"][status_name] = point["status_counts"].get(status_name, 0) + cnt

    return sorted(by_date.values(), key=lambda p: p["date"])


def marketplace_comparison(db: Session, filters: OrderFilters) -> list[dict]:
    """Orders/Quantity/Revenue/Delivered per Platform - platform names come from whatever
    Platforms actually have orders in range, never a hardcoded list. Powers the Platform
    Performance chart, which shows one metric at a time (toggled) rather than all four on
    a shared axis - Revenue is on a completely different scale than the counts.

    order_count and delivered_count both count DISTINCT order_id, not rows - a single order
    (one Order ID, two products) is placed on one platform and, when delivered, delivered as
    one order, so it must count as 1 either way, not 2."""
    rows = (
        apply_filters(base_query(db), filters)
        .join(OrderingPlatform, OrderingData.platform_id == OrderingPlatform.platform_id)
        .outerjoin(OrderStatus, OrderingData.order_status_id == OrderStatus.status_id)
        .with_entities(
            OrderingPlatform.platform_name,
            func.count(func.distinct(OrderingData.order_id)),
            func.sum(OrderingData.quantity),
            func.sum(OrderingData.total_amount),
            func.count(func.distinct(case((OrderStatus.status_name == DELIVERED_STATUS, OrderingData.order_id)))),
        )
        .group_by(OrderingPlatform.platform_name)
        .all()
    )
    result = [
        {
            "platform": name,
            "order_count": cnt,
            "quantity": int(qty or 0),
            "revenue": float(rev or 0),
            "delivered_count": int(delivered or 0),
        }
        for name, cnt, qty, rev, delivered in rows
    ]
    result.sort(key=lambda r: -r["revenue"])
    return result
