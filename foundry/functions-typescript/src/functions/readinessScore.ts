import type { Double } from "@osdk/functions";
import { UserFacingError } from "@osdk/functions";
import { isReadinessStatus, readinessScore as score } from "../readiness.js";

/**
 * Foundry Function (TypeScript v2): explainable readiness score for one asset, also used for
 * what-if analysis from Workshop (pass hypothetical inputs). Returns the score; the breakdown is
 * exposed by `readinessScoreBreakdown`.
 */
export default function readinessScore(
  status: string,
  mtbfRatio?: Double,
  faultTrendRatio?: Double,
  pmOverdueDays?: Double,
): Double {
  if (!isReadinessStatus(status)) {
    throw new UserFacingError(`Unknown readiness status "${status}". Expected FMC, PMC, NMCM or NMCS.`);
  }
  return score(status, mtbfRatio, faultTrendRatio, pmOverdueDays).score as Double;
}
