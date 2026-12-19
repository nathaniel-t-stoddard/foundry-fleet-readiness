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
const round = (x: number, dp: number) => {
  const f = 10 ** dp;
  return Math.round((x + Number.EPSILON) * f) / f;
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
    score: round(clamp(base - reliability - trend - pm, 0, 100), 1),
    statusBase: base,
    reliabilityPenalty: round(reliability, 2),
    faultTrendPenalty: round(trend, 2),
    pmOverduePenalty: round(pm, 2),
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
