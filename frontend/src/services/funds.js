import { apiDelete, apiDownload, apiGet, apiPost, apiPostForm, apiPut } from "./api";

export const listInwardFunds = (params) => apiGet("/funds", params);
export const createInwardFund = (data) => apiPost("/funds", data);
export const updateInwardFund = (id, data) => apiPut(`/funds/${id}`, data);
export const deleteInwardFund = (id) => apiDelete(`/funds/${id}`);

export const getFundBalance = (params) => apiGet("/funds/balance", params);
export const exportFundBalance = (params) => apiDownload("/funds/balance/export", params);

export const getFundStatement = (params) => apiGet("/funds/statement", params);
export const exportFundStatement = (params) => apiDownload("/funds/statement/export", params);

export const downloadFundImportTemplate = () => apiDownload("/funds/import/template");

export function previewFundImport(file) {
  const form = new FormData();
  form.append("file", file);
  return apiPostForm("/funds/import/preview", form);
}

export function confirmFundImport(importToken) {
  const form = new FormData();
  form.append("import_token", importToken);
  return apiPostForm("/funds/import/confirm", form);
}
