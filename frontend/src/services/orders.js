import { apiDelete, apiDownload, apiGet, apiPost, apiPut, apiPostForm } from "./api";

export const listOrders = (params) => apiGet("/orders", params);
// Sums across every order matching the current filters, not just the current page - same
// filters as listOrders, called alongside it so the Orders page can show a filtered total
// without paging through everything by hand.
export const getOrderTotals = (params) => apiGet("/orders/totals", params);
export const getOrder = (id) => apiGet(`/orders/${id}`);
export const createOrder = (data) => apiPost("/orders", data);
export const updateOrder = (id, data) => apiPut(`/orders/${id}`, data);
export const deleteOrder = (id) => apiDelete(`/orders/${id}`);

export const getDashboardStats = (params) => apiGet("/dashboard/stats", params);

export const exportOrders = (params) => apiDownload("/orders/export", params);

export const downloadOrderImportTemplate = () => apiDownload("/orders/import/template");
export const downloadStatusImportTemplate = () => apiDownload("/orders/status-import/template");
export const downloadFlyerImportTemplate = () => apiDownload("/orders/flyer-import/template");

export function previewOrderImport({ file, defaultPlatformId, defaultOrderedBy, defaultCompanyId, orderSource }) {
  const form = new FormData();
  form.append("file", file);
  if (defaultPlatformId) form.append("default_platform_id", defaultPlatformId);
  if (defaultOrderedBy) form.append("default_ordered_by", defaultOrderedBy);
  if (defaultCompanyId) form.append("default_company_id", defaultCompanyId);
  form.append("order_source", orderSource || "Manual");
  return apiPostForm("/orders/import/preview", form);
}

export function confirmOrderImport(importToken) {
  const form = new FormData();
  form.append("import_token", importToken);
  return apiPostForm("/orders/import/confirm", form);
}

export function previewStatusImport(file) {
  const form = new FormData();
  form.append("file", file);
  return apiPostForm("/orders/status-import/preview", form);
}

export function confirmStatusImport(importToken) {
  const form = new FormData();
  form.append("import_token", importToken);
  return apiPostForm("/orders/status-import/confirm", form);
}

export function previewFlyerImport(file) {
  const form = new FormData();
  form.append("file", file);
  return apiPostForm("/orders/flyer-import/preview", form);
}

export function confirmFlyerImport(importToken) {
  const form = new FormData();
  form.append("import_token", importToken);
  return apiPostForm("/orders/flyer-import/confirm", form);
}
