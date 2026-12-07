// Chart styling in one place, taken from the design tokens (not Recharts' defaults).
export const CHART = {
  accent: "#0f766e",
  ink: "#1b1b19",
  accentSoft: "#9ccfc8",
  high: "#b42318",
  grey: "#c9c9c2",
  line: "#e1e1dc",
  tick: { fill: "#6a6a63", fontSize: 11, fontFamily: "IBM Plex Mono, monospace" },
  tooltip: {
    border: "1px solid #e1e1dc",
    borderRadius: 6,
    boxShadow: "none",
    fontSize: 12,
    fontFamily: "IBM Plex Sans, sans-serif",
    padding: "6px 10px",
  },
} as const;
