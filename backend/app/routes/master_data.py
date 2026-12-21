"""CRUD routes for the simple master tables. All built on the shared factory in
app/utils/crud_router.py since these tables share the same id / fields / status shape.
"""

from app.auth.roles import can_read, can_write_master
from app.models.funds import Bank, Company
from app.models.lookups import BillingParty, CustomerType, OrderStatus, PaymentMethod
from app.models.platform import OrderingPlatform, PlatformAccount
from app.models.product import Brand, ProductModel, ProductVariant
from app.schemas.funds import BankCreate, BankRead, BankUpdate, CompanyCreate, CompanyRead, CompanyUpdate
from app.schemas.lookups import (
    BillingPartyCreate,
    BillingPartyRead,
    BillingPartyUpdate,
    CustomerTypeCreate,
    CustomerTypeRead,
    CustomerTypeUpdate,
    OrderStatusCreate,
    OrderStatusRead,
    OrderStatusUpdate,
    PaymentMethodCreate,
    PaymentMethodRead,
    PaymentMethodUpdate,
)
from app.schemas.platform import (
    PlatformAccountCreate,
    PlatformAccountRead,
    PlatformAccountUpdate,
    PlatformCreate,
    PlatformRead,
    PlatformUpdate,
)
from app.schemas.product import (
    BrandCreate,
    BrandRead,
    BrandUpdate,
    ModelCreate,
    ModelRead,
    ModelUpdate,
    VariantCreate,
    VariantRead,
    VariantUpdate,
)
from app.services.sku import generate_billing_code, generate_model_code, generate_variant_sku
from app.utils.crud_router import make_crud_router


def _resolve_variant_attrs(data: dict, item, db) -> tuple[str | None, str | None, str | None, str | None]:
    """The smart SKU needs Brand/Model names, but the create/update payload only ever
    carries model_id - resolved here via the FK chain, falling back to the existing row's
    own values for whatever the update didn't resubmit."""
    model_id = data.get("model_id", item.model_id if item else None)
    variant_spec = data.get("variant_spec", item.variant_spec if item else None)
    color = data.get("color", item.color if item else None)
    model = db.get(ProductModel, model_id) if model_id else None
    brand = db.get(Brand, model.brand_id) if model else None
    return (brand.brand_name if brand else None, model.model_name if model else None, variant_spec, color)


def _fill_variant_sku(data: dict, db) -> dict:
    if not data.get("sku"):
        brand, model_name, spec, color = _resolve_variant_attrs(data, None, db)
        data["sku"] = generate_variant_sku(db, brand, model_name, spec, color)
    return data


def _fill_variant_sku_on_update(data: dict, item, db) -> dict:
    # "sku" only shows up here if the field was actually submitted (exclude_unset) - an
    # explicit blank means the code was cleared, so regenerate rather than leave it empty.
    if "sku" in data and not data["sku"]:
        brand, model_name, spec, color = _resolve_variant_attrs(data, item, db)
        data["sku"] = generate_variant_sku(db, brand, model_name, spec, color)
    return data


def _resolve_model_attrs(data: dict, item, db) -> tuple[str | None, str | None]:
    brand_id = data.get("brand_id", item.brand_id if item else None)
    model_name = data.get("model_name", item.model_name if item else None)
    brand = db.get(Brand, brand_id) if brand_id else None
    return (brand.brand_name if brand else None, model_name)


def _fill_model_code(data: dict, db) -> dict:
    if not data.get("model_code"):
        brand, model_name = _resolve_model_attrs(data, None, db)
        data["model_code"] = generate_model_code(db, brand, model_name)
    return data


def _fill_model_code_on_update(data: dict, item, db) -> dict:
    if "model_code" in data and not data["model_code"]:
        brand, model_name = _resolve_model_attrs(data, item, db)
        data["model_code"] = generate_model_code(db, brand, model_name)
    return data


def _fill_billing_code(data: dict, db) -> dict:
    if not data.get("billing_code"):
        data["billing_code"] = generate_billing_code(db, data.get("state"), data.get("city"), data.get("gst_name"))
    return data


def _fill_billing_code_on_update(data: dict, item, db) -> dict:
    if "billing_code" in data and not data["billing_code"]:
        state = data.get("state", item.state)
        city = data.get("city", item.city)
        gst_name = data.get("gst_name", item.gst_name)
        data["billing_code"] = generate_billing_code(db, state, city, gst_name)
    return data


platforms_router = make_crud_router(
    model=OrderingPlatform,
    id_field="platform_id",
    create_schema=PlatformCreate,
    update_schema=PlatformUpdate,
    read_schema=PlatformRead,
    prefix="/api/platforms",
    tags=["platforms"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="platform_name",
)

platform_accounts_router = make_crud_router(
    model=PlatformAccount,
    id_field="account_id",
    create_schema=PlatformAccountCreate,
    update_schema=PlatformAccountUpdate,
    read_schema=PlatformAccountRead,
    prefix="/api/platform-accounts",
    tags=["platform-accounts"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="account_identifier",
    search_fields=["phone_number", "parent_email", "label"],
    search_join=(OrderingPlatform, "platform_id", "platform_name"),
    filter_fields=["platform_id"],
)

brands_router = make_crud_router(
    model=Brand,
    id_field="brand_id",
    create_schema=BrandCreate,
    update_schema=BrandUpdate,
    read_schema=BrandRead,
    prefix="/api/brands",
    tags=["brands"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="brand_name",
)

models_router = make_crud_router(
    model=ProductModel,
    id_field="model_id",
    create_schema=ModelCreate,
    update_schema=ModelUpdate,
    read_schema=ModelRead,
    prefix="/api/models",
    tags=["models"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="model_name",
    search_fields=["model_code"],
    search_join=(Brand, "brand_id", "brand_name"),
    filter_fields=["brand_id"],
    before_create=_fill_model_code,
    before_update=_fill_model_code_on_update,
)

variants_router = make_crud_router(
    model=ProductVariant,
    id_field="variant_id",
    create_schema=VariantCreate,
    update_schema=VariantUpdate,
    read_schema=VariantRead,
    prefix="/api/variants",
    tags=["variants"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="variant_spec",
    search_fields=["color", "sku"],
    search_join=(ProductModel, "model_id", "model_name"),
    filter_fields=["model_id"],
    before_create=_fill_variant_sku,
    before_update=_fill_variant_sku_on_update,
)

customer_types_router = make_crud_router(
    model=CustomerType,
    id_field="customer_type_id",
    create_schema=CustomerTypeCreate,
    update_schema=CustomerTypeUpdate,
    read_schema=CustomerTypeRead,
    prefix="/api/customer-types",
    tags=["customer-types"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="customer_type",
)

billing_parties_router = make_crud_router(
    model=BillingParty,
    id_field="billing_party_id",
    create_schema=BillingPartyCreate,
    update_schema=BillingPartyUpdate,
    read_schema=BillingPartyRead,
    prefix="/api/billing-parties",
    tags=["billing-parties"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="gst_name",
    search_fields=["gst_no", "billing_code"],
    before_create=_fill_billing_code,
    before_update=_fill_billing_code_on_update,
)

payment_methods_router = make_crud_router(
    model=PaymentMethod,
    id_field="payment_method_id",
    create_schema=PaymentMethodCreate,
    update_schema=PaymentMethodUpdate,
    read_schema=PaymentMethodRead,
    prefix="/api/payment-methods",
    tags=["payment-methods"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="method_name",
)

order_statuses_router = make_crud_router(
    model=OrderStatus,
    id_field="status_id",
    create_schema=OrderStatusCreate,
    update_schema=OrderStatusUpdate,
    read_schema=OrderStatusRead,
    prefix="/api/order-statuses",
    tags=["order-statuses"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="status_name",
)

companies_router = make_crud_router(
    model=Company,
    id_field="company_id",
    create_schema=CompanyCreate,
    update_schema=CompanyUpdate,
    read_schema=CompanyRead,
    prefix="/api/companies",
    tags=["companies"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="company_name",
    search_fields=["gst_no"],
)

banks_router = make_crud_router(
    model=Bank,
    id_field="bank_id",
    create_schema=BankCreate,
    update_schema=BankUpdate,
    read_schema=BankRead,
    prefix="/api/banks",
    tags=["banks"],
    read_role=can_read,
    write_role=can_write_master,
    search_field="bank_name",
)

ALL_MASTER_ROUTERS = [
    platforms_router,
    platform_accounts_router,
    brands_router,
    models_router,
    variants_router,
    customer_types_router,
    billing_parties_router,
    payment_methods_router,
    order_statuses_router,
    companies_router,
    banks_router,
]
