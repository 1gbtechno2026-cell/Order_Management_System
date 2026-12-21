import { apiDownload, apiPostForm } from "./api";

export const downloadPlatformAccountImportTemplate = () => apiDownload("/platform-accounts/import/template");

export function previewPlatformAccountImport(file) {
  const form = new FormData();
  form.append("file", file);
  return apiPostForm("/platform-accounts/import/preview", form);
}

export function confirmPlatformAccountImport(importToken) {
  const form = new FormData();
  form.append("import_token", importToken);
  return apiPostForm("/platform-accounts/import/confirm", form);
}
