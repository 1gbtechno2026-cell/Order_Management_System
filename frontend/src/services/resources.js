import { apiDelete, apiDownload, apiGet, apiPost, apiPut } from "./api";

export const revealPaymentCard = (cardId) => apiPost(`/payment-cards/${cardId}/reveal`);

/** Every Master Data table (Platforms, Brands, Models, Variants, Billing Parties, Payment
 * Cards, ...) as one workbook, one sheet each - see excel_export.py::export_all_master_data_to_excel. */
export const exportAllMasterData = () => apiDownload("/master-data/export");

/** Shared shape for the master-data endpoints, which are all list/get/create/update/disable. */
export function makeResource(basePath) {
  return {
    list: (params) => apiGet(basePath, params),
    get: (id) => apiGet(`${basePath}/${id}`),
    create: (data) => apiPost(basePath, data),
    update: (id, data) => apiPut(`${basePath}/${id}`, data),
    remove: (id) => apiDelete(`${basePath}/${id}`),
  };
}

export const platforms = makeResource("/platforms");
export const platformAccounts = makeResource("/platform-accounts");
export const brands = makeResource("/brands");
export const models = makeResource("/models");
export const variants = makeResource("/variants");
export const customerTypes = makeResource("/customer-types");
export const billingParties = makeResource("/billing-parties");
export const paymentMethods = makeResource("/payment-methods");
export const orderStatuses = makeResource("/order-statuses");
export const users = makeResource("/users");
export const paymentCards = makeResource("/payment-cards");
export const companies = makeResource("/companies");
export const banks = makeResource("/banks");
