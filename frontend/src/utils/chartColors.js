// Fixed-order categorical palette for platforms/brands/series - assigned by position,
// never regenerated per render, so a filter that changes which series are present doesn't
// repaint the ones that remain (see the dataviz "color follows the entity" rule). Indigo,
// teal, and coral lead since those are the most-seen slots (a 2-3 category donut, the top
// bars in a ranked chart) - the palette still holds up further in for larger category counts.
export const CATEGORY_COLORS = [
  "#6366f1", // indigo
  "#14b8a6", // teal
  "#fb7360", // coral
  "#f59e0b", // amber
  "#a78bfa", // violet
  "#38bdf8", // sky
  "#34d399", // emerald
  "#fb7185", // rose
];

export function categoryColor(index) {
  return CATEGORY_COLORS[index % CATEGORY_COLORS.length];
}

// Status colors are semantic (state), not categorical (identity) - reserved hues that
// never double as a generic "series 4" color. Falls back to rotating the categorical
// palette for any status name we don't have a fixed opinion about, so a custom status
// (e.g. "Returned") still gets a stable, distinguishable color instead of always gray.
const STATUS_COLOR_MAP = {
  delivered: "#1e9e6a",
  placed: "#3d7fe0",
  cancelled: "#e5484d",
  canceled: "#e5484d",
  returned: "#b8720e",
  refunded: "#b8720e",
  pending: "#b8720e",
  "in transit": "#8a7bff",
};

export function statusColor(statusName, fallbackIndex = 0) {
  const key = (statusName || "").trim().toLowerCase();
  return STATUS_COLOR_MAP[key] || categoryColor(fallbackIndex);
}
