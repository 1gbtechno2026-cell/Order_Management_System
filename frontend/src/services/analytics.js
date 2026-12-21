import { apiDownload, apiGet } from "./api";

export const getProductBreakdown = (params) => apiGet("/dashboard/breakdown/products", params);
export const getGstBreakdown = (params) => apiGet("/dashboard/breakdown/gst", params);
export const getCardBreakdown = (params) => apiGet("/dashboard/breakdown/cards", params);
export const getEmployeeBreakdown = (params) => apiGet("/dashboard/breakdown/employees", params);
export const exportCardBreakdown = (params) => apiDownload("/dashboard/breakdown/cards/export", params);
export const getOrdersTrend = (params) => apiGet("/dashboard/trend", params);
export const getMarketplaceComparison = (params) => apiGet("/dashboard/marketplace", params);
