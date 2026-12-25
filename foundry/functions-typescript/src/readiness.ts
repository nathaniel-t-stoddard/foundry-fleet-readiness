/**
 * Readiness rules shared by the pipeline (Python), the Ontology emulator and these Functions.
 * All three implementations are tested against foundry/ontology/test-vectors/readiness.json.
 */

export type ReadinessStatus = "FMC" | "PMC" | "NMCM" | "NMCS";

export const STATUS_BASE: Record<ReadinessStatus, number> = { FMC: 100, PMC: 75, NMCM: 35, NMCS: 25 };
export const SUPPLY_HOLD_STATUSES = ["awaiting_parts", "parts_in_transit"] as const;
export const OPEN_STATUSES = ["open", "in_work", "awaiting_parts", "parts_in_transit"] as const;

export interface ScoreBreakdown {
  score: number;
  statusBase: number;
  reliabilityPenalty: number;
  faultTrendPenalty: number;
  pmOverduePenalty: number;
}

export interface OpenWorkOrder {
  workOrderType: string;
  status: string;
  priority: number | null;
}

const clamp = (x: number, lo: number, hi: number) => Math.max(lo, Math.min(hi, x));
/**
 * Round half up to `dp` decimals after snapping to 9 decimals, so binary noise such as 93.349999...
 * (100 - 10 * 0.665) still counts as the half. Same double operations as the Python and Polars
 * implementations (fleet_readiness.utils.readiness.round_half_up), so results are bit-for-bit equal.
 */
export const roundHalfUp = (x: number, dp: number) => {
  const snapped = Math.floor(x * 1e9 + 0.5); // an integer, exact while below 2^53
  const step = 10 ** (9 - dp);
  return Math.floor((snapped + step / 2) / step) / 10 ** dp;
};

export function isReadinessStatus(s: string): s is ReadinessStatus {
  return s in STATUS_BASE;
}

/** Explainable 0-100 score: status base minus reliability, fault-trend and overdue-PM penalties. */
export function readinessScore(
  status: ReadinessStatus,
  mtbfRatio: number | null | undefined,
  faultTrendRatio: number | null | undefined,
  pmOverdueDays: number | null | undefined,
): ScoreBreakdown {
  const base = STATUS_BASE[status];
  const reliability = 20 * clamp(1 - (mtbfRatio ?? 1), 0, 0.5);
  const trend = 10 * clamp((faultTrendRatio ?? 1) - 1, 0, 1);
  const pm = Math.min(10, Math.max(0, pmOverdueDays ?? 0) / 3);
  return {
    score: roundHalfUp(clamp(base - reliability - trend - pm, 0, 100), 1),
    statusBase: base,
    reliabilityPenalty: roundHalfUp(reliability, 2),
    faultTrendPenalty: roundHalfUp(trend, 2),
    pmOverduePenalty: roundHalfUp(pm, 2),
  };
}

/** Status derived from open work orders: supply hold > grounding maintenance > open corrective > FMC. */
export function deriveStatus(openWorkOrders: readonly OpenWorkOrder[]): ReadinessStatus {
  if (openWorkOrders.some((w) => (SUPPLY_HOLD_STATUSES as readonly string[]).includes(w.status))) return "NMCS";
  const corrective = openWorkOrders.filter((w) => w.workOrderType === "corrective");
  if (corrective.some((w) => w.priority === 1 || (w.priority === 2 && w.status === "in_work"))) return "NMCM";
  if (corrective.length > 0) return "PMC";
  return "FMC";
}
