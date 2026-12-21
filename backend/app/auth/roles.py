from app.auth.deps import require_role
from app.models.user import UserRole

ADMIN = UserRole.ADMIN.value
ORDERING = UserRole.ORDERING.value
DATA_ANALYST = UserRole.DATA_ANALYST.value
VIEWER = UserRole.VIEWER.value

# Anyone signed in can read master data and orders.
can_read = require_role(ADMIN, ORDERING, DATA_ANALYST, VIEWER)

# Master data: only Admin manages platforms/brands/models/etc (section 12 of the spec).
can_write_master = require_role(ADMIN)

# Orders: Admin and Ordering can add/edit; only Admin can delete.
can_write_orders = require_role(ADMIN, ORDERING)
can_delete_orders = require_role(ADMIN)

# Import/export: Admin and Ordering can import, everyone who can read can export.
can_import = require_role(ADMIN, ORDERING)
can_export = require_role(ADMIN, ORDERING, DATA_ANALYST)

can_manage_users = require_role(ADMIN)

# Payment Cards are PCI-sensitive: only Admin ever creates/edits/deletes one by hand.
# Everyone who can already read is trusted to bulk-import (upload) new ones through the
# reviewed preview -> confirm spreadsheet flow, and to view the list - named separately
# from can_write_master/can_import so Payment Cards' own permission can be tightened or
# loosened later without touching every other master-data screen or import.
can_manage_payment_cards = require_role(ADMIN)
can_import_payment_cards = can_read
