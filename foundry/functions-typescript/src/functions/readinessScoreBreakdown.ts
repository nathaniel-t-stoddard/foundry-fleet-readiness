import type { Double } from "@osdk/functions";
import { UserFacingError } from "@osdk/functions";
import { isReadinessStatus, readinessScore } from "../readiness.js";

/** Foundry Function (TypeScript v2): the score's components, for the Asset 360 explanation panel. */
export default function readinessScoreBreakdown(
  status: string,
  mtbfRatio?: Double,
  faultTrendRatio?: Double,
  pmOverdueDays?: Double,
): {
  score: Double;
  statusBase: Double;
  reliabilityPenalty: Double;
  faultTrendPenalty: Double;
  pmOverduePenalty: Double;
} {
  if (!isReadinessStatus(status)) {
    throw new UserFacingError(`Unknown readiness status "${status}".`);
  }
  const b = readinessScore(status, mtbfRatio, faultTrendRatio, pmOverdueDays);
  return {
    score: b.score as Double,
    statusBase: b.statusBase as Double,
    reliabilityPenalty: b.reliabilityPenalty as Double,
    faultTrendPenalty: b.faultTrendPenalty as Double,
    pmOverduePenalty: b.pmOverduePenalty as Double,
  };
}
