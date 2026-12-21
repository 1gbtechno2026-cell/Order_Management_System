export const ROLES = {
  ADMIN: "Admin",
  ORDERING: "Ordering",
  DATA_ANALYST: "Data Analyst",
  VIEWER: "Viewer",
};

export const CAN_WRITE_MASTER = [ROLES.ADMIN];
export const CAN_WRITE_ORDERS = [ROLES.ADMIN, ROLES.ORDERING];
export const CAN_DELETE_ORDERS = [ROLES.ADMIN];
export const CAN_IMPORT = [ROLES.ADMIN, ROLES.ORDERING];
export const CAN_EXPORT = [ROLES.ADMIN, ROLES.ORDERING, ROLES.DATA_ANALYST];
export const CAN_MANAGE_USERS = [ROLES.ADMIN];

// Payment Cards are PCI-sensitive: only Admin adds/edits/deletes one by hand. Everyone else
// can still view the list and bulk-import (upload) new ones through the reviewed preview ->
// confirm spreadsheet flow.
export const CAN_MANAGE_PAYMENT_CARDS = [ROLES.ADMIN];
export const CAN_IMPORT_PAYMENT_CARDS = [ROLES.ADMIN, ROLES.ORDERING, ROLES.DATA_ANALYST, ROLES.VIEWER];
