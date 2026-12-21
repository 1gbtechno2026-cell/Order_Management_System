import { apiDownload, apiPostForm } from "./api";

export const downloadPaymentCardImportTemplate = () => apiDownload("/payment-cards/import/template");

export function previewPaymentCardImport(file) {
  const form = new FormData();
  form.append("file", file);
  return apiPostForm("/payment-cards/import/preview", form);
}

export function confirmPaymentCardImport(importToken) {
  const form = new FormData();
  form.append("import_token", importToken);
  return apiPostForm("/payment-cards/import/confirm", form);
}
