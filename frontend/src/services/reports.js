import { apiDownload, apiGet } from "./api";

export const getSummaryMonths = () => apiGet("/reports/monthly-summary/months");
export const getRecentUploads = () => apiGet("/reports/uploads");
export const getMonthlySummary = ({ month, batchId, platformId, pincode, modelId, cardId } = {}) =>
  apiGet("/reports/monthly-summary", {
    month, batch_id: batchId, platform_id: platformId, pincode, model_id: modelId, card_id: cardId,
  });
export const exportMonthlySummary = ({ month, batchId, platformId, pincode, modelId, cardId } = {}) =>
  apiDownload("/reports/monthly-summary/export", {
    month, batch_id: batchId, platform_id: platformId, pincode, model_id: modelId, card_id: cardId,
  });
export const exportModelDrilldown = ({ month, batchId, platformId, pincode, modelId, cardId } = {}) =>
  apiDownload("/reports/monthly-summary/model-drilldown/export", {
    month, batch_id: batchId, platform_id: platformId, pincode, model_id: modelId, card_id: cardId,
  });

/** "2026-09" -> "September 2026" */
export function monthLabel(month) {
  const [y, m] = month.split("-");
  return new Date(Number(y), Number(m) - 1, 1).toLocaleDateString("en-IN", { month: "long", year: "numeric" });
}
