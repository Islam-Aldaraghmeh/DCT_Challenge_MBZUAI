/** The windows an optimisation question can ask about (inside the forecast window, Aug 2025 – Feb 2026). */
export const SEASONS: Record<string, [string, string]> = {
  "Sep–Nov 2025": ["2025-09-01", "2025-11-30"],
  "Dec 2025–Feb 2026": ["2025-12-01", "2026-02-28"],
  "whole window": ["2025-08-01", "2026-02-28"],
};
