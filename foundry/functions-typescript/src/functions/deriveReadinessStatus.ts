import type { Integer } from "@osdk/functions";
import { UserFacingError } from "@osdk/functions";
import { deriveStatus } from "../readiness.js";

/**
 * Foundry Function (TypeScript v2): readiness status from an asset's open work orders, passed as
 * parallel arrays (type, status, priority) so it can run from a Workshop variable or an Action rule.
 */
export default function deriveReadinessStatus(
  workOrderTypes: string[],
  statuses: string[],
  priorities: Integer[],
): string {
  if (workOrderTypes.length !== statuses.length || statuses.length !== priorities.length) {
    throw new UserFacingError("workOrderTypes, statuses and priorities must have the same length.");
  }
  return deriveStatus(
    statuses.map((status, i) => ({ status, workOrderType: workOrderTypes[i] ?? "", priority: priorities[i] ?? null })),
  );
}
