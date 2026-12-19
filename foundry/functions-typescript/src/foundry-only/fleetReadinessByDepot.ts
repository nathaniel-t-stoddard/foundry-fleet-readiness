/**
 * Foundry-only: Function "fleetReadinessByDepot" as deployed in a Foundry Code Repository
 * (TypeScript v2 Functions). It uses the repository's generated Ontology SDK (`@ontology/sdk`), so
 * it is excluded from the local type-check (see tsconfig.json). The emulator's implementation is
 * backend/app/services/functions.py (fn_fleet_readiness_by_depot), with the same output shape.
 */
import type { Client } from "@osdk/client";
import type { Double, Integer } from "@osdk/functions";
import { Asset, Depot } from "@ontology/sdk";

const STATUSES = ["FMC", "PMC", "NMCM", "NMCS"] as const;
type Status = (typeof STATUSES)[number];

interface DepotRollup extends Record<Status, Integer> {
  depotId: string;
  name?: string;
  latitude?: Double;
  longitude?: Double;
  total: Integer;
  missionCapableRate: Double;
  avgReadinessScore: Double;
}

export default async function fleetReadinessByDepot(client: Client, assetType?: string) {
  const assets = assetType ? client(Asset).where({ assetType: { $eq: assetType } }) : client(Asset);
  // Server-side aggregation: one row per (depot, status) with a count and the mean readiness score.
  const groups = await assets.aggregate({
    $select: { $count: "unordered", "readinessScore:avg": "unordered" },
    $groupBy: { depotId: "exact", readinessStatus: "exact" },
  });
  const depots = new Map((await client(Depot).fetchPage({ $pageSize: 100 })).data.map((d) => [d.depotId, d]));

  const byDepot = new Map<string, DepotRollup & { scoreSum: number }>();
  for (const g of groups) {
    const depotId = String(g.$group.depotId);
    const status = g.$group.readinessStatus as Status;
    const depot = depots.get(depotId);
    const row =
      byDepot.get(depotId) ??
      ({
        depotId,
        name: depot?.name,
        latitude: depot?.latitude,
        longitude: depot?.longitude,
        total: 0,
        FMC: 0,
        PMC: 0,
        NMCM: 0,
        NMCS: 0,
        missionCapableRate: 0,
        avgReadinessScore: 0,
        scoreSum: 0,
      } as DepotRollup & { scoreSum: number });
    row[status] += g.$count;
    row.total += g.$count;
    row.scoreSum += (g.readinessScore.avg ?? 0) * g.$count;
    byDepot.set(depotId, row);
  }

  const rows = [...byDepot.values()]
    .sort((a, b) => a.depotId.localeCompare(b.depotId))
    .map(({ scoreSum, ...r }) => ({
      ...r,
      missionCapableRate: round((r.FMC + r.PMC) / (r.total || 1), 4),
      avgReadinessScore: round(scoreSum / (r.total || 1), 1),
    }));
  const total = rows.reduce((n, r) => n + r.total, 0);
  const fleet = Object.fromEntries(STATUSES.map((s) => [s, rows.reduce((n, r) => n + r[s], 0)])) as Record<
    Status,
    Integer
  >;
  return {
    assetType: assetType ?? null,
    fleet: { total, ...fleet, missionCapableRate: round((fleet.FMC + fleet.PMC) / (total || 1), 4) },
    depots: rows,
  };
}

function round(value: number, digits: number): Double {
  const f = 10 ** digits;
  return Math.round(value * f) / f;
}
