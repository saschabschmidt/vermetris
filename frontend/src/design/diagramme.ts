// Direkte, im data-theme-Container definierte Tokens für SVG und Recharts.
// @theme inline ist für Tailwind-Utilities, nicht für SVG-/JS-Werte gedacht.
export const diagrammAchse = { fill: "var(--vm-muted)", fontSize: 12 };
export const diagrammTooltip = {
  contentStyle: { background: "var(--vm-surface)", border: "1px solid var(--vm-diagramm-raster)", borderRadius: 8, color: "var(--vm-ink)", fontSize: 13 },
  labelStyle: { color: "var(--vm-ink)", fontWeight: 600 },
  itemStyle: { color: "var(--vm-ink)" },
};
