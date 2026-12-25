"use client";

import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useMemo, useState } from "react";
import { DepotMap, type MapDepot } from "@/components/map/DepotMap";
import type { FleetRollup } from "@/components/shell/ReadinessStrip";
import { useUi } from "@/components/shell/ui-context";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { Empty, ErrorState, Loading } from "@/components/ui/States";
import { ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { hours, num, plural } from "@/lib/format";
import { getOntologyClient } from "@/lib/ontology";
import { useFunction } from "@/lib/ontology/hooks";

interface PlanTransfer {
  partNumber: string;
  nomenclature?: string | null;
  originDepotId: string;
  destinationDepotId: string;
  quantity: number;
  transitHours: number;
  workOrderId: string | null;
  assetId: string | null;
}
interface Plan {
  method: string;
  status: string;
  restoredCount: number;
  restoredAssets: string[];
  weightedValue: number;
  solveMs: number;
  transfers: PlanTransfer[];
}
interface Recommendation {
  horizonHours: number;
  nmcsAssets: number;
  recommended: Plan;
  baseline: Plan;
  improvement: { additionalAssetsRestored: number; additionalWeightedValue: number };
}

const HORIZONS = [24, 48, 72, 120];

function PlanSummary({ plan, label, emphasis }: { plan: Plan; label: string; emphasis?: boolean }) {
  return (
    <div className={clsx("rounded-[3px] border px-4 py-3", emphasis ? "border-ink bg-white" : "border-rule")}>
      <div className="text-[13px] text-muted">{label}</div>
      <div className="mt-1 flex items-baseline gap-2">
        <span className="h-display text-[40px] leading-none">{plan.restoredCount}</span>
        <span className="text-[14px] text-ink-2">assets restored</span>
      </div>
      <div className="mt-1.5 text-[13px] text-muted">
        mission-weighted value {num(plan.weightedValue, 2)}, {plural(plan.transfers.length, "transfer")}, solved in{" "}
        {num(plan.solveMs, 1)} ms
      </div>
    </div>
  );
}

export default function PlannerPage() {
  const [horizon, setHorizon] = useState(48);
  const { can } = useAuth();
  const { openAction } = useUi();
  const queryClient = useQueryClient();
  const rec = useFunction<Recommendation>("recommendPartTransfers", { horizonHours: horizon });
  const rollup = useFunction<FleetRollup>("fleetReadinessByDepot");
  const [applying, setApplying] = useState<{ done: number; failed: string[]; total: number } | null>(null);

  const depots: MapDepot[] = useMemo(
    () =>
      (rollup.data?.depots ?? []).map((d) => ({
        depotId: d.depotId,
        name: d.name,
        latitude: d.latitude,
        longitude: d.longitude,
        total: d.total,
        missionCapableRate: d.missionCapableRate,
        counts: { FMC: d.FMC, PMC: d.PMC, NMCM: d.NMCM, NMCS: d.NMCS },
      })),
    [rollup.data],
  );
  const transfers = rec.data?.recommended.transfers ?? [];
  const lanes = useMemo(() => {
    const seen = new Map<string, { from: string; to: string; qty: number }>();
    for (const t of transfers) {
      const k = `${t.originDepotId}->${t.destinationDepotId}`;
      const cur = seen.get(k) ?? { from: t.originDepotId, to: t.destinationDepotId, qty: 0 };
      cur.qty += t.quantity;
      seen.set(k, cur);
    }
    return [...seen.values()].map((l) => ({ ...l, label: `${l.from} to ${l.to}: ${l.qty} parts` }));
  }, [transfers]);

  const greedyOnly = useMemo(() => {
    if (!rec.data) return [];
    const opt = new Set(rec.data.recommended.restoredAssets);
    return rec.data.baseline.restoredAssets.filter((a) => !opt.has(a));
  }, [rec.data]);
  const optOnly = useMemo(() => {
    if (!rec.data) return [];
    const base = new Set(rec.data.baseline.restoredAssets);
    return rec.data.recommended.restoredAssets.filter((a) => !base.has(a));
  }, [rec.data]);

  async function applyAll() {
    const client = await getOntologyClient();
    const failed: string[] = [];
    setApplying({ done: 0, failed, total: transfers.length });
    for (const [i, t] of transfers.entries()) {
      try {
        await client.applyAction("transferPart", {
          part: t.partNumber,
          fromDepot: t.originDepotId,
          toDepot: t.destinationDepotId,
          quantity: t.quantity,
          ...(t.workOrderId ? { workOrder: t.workOrderId } : {}),
        });
      } catch (e) {
        failed.push(`${t.partNumber} for ${t.workOrderId ?? "stock"}: ${e instanceof ApiError ? e.message : "failed"}`);
      }
      setApplying({ done: i + 1, failed: [...failed], total: transfers.length });
    }
    await queryClient.invalidateQueries();
  }

  return (
    <div className="mx-auto max-w-[1500px]">
      <PageHeader
        title="Part transfer planner"
        actions={
          <fieldset className="flex items-center gap-2 text-[13px] text-muted">
            <legend className="sr-only">Planning horizon</legend>
            Parts must arrive within
            {HORIZONS.map((h) => (
              <button
                key={h}
                type="button"
                aria-pressed={horizon === h}
                onClick={() => setHorizon(h)}
                className={clsx(
                  "h-9 rounded-[3px] border px-3 text-sm",
                  horizon === h ? "border-ink bg-ink text-panel" : "border-rule bg-panel text-ink hover:border-ink-2",
                )}
              >
                {h} h
              </button>
            ))}
          </fieldset>
        }
      >
        Assets down for supply can often be restored by moving parts between depots. The optimizer picks the transfers
        that restore the most mission-weighted assets; the baseline is the greedy rule planners use by hand.
      </PageHeader>

      {rec.error ? <ErrorState error={rec.error} /> : null}
      {rec.isLoading || !rec.data ? (
        <Loading label="Solving" />
      ) : (
        <>
          <div className="grid gap-3 md:grid-cols-[1fr_1fr_1.1fr]">
            <PlanSummary plan={rec.data.recommended} label="Optimized plan (mixed-integer program)" emphasis />
            <PlanSummary plan={rec.data.baseline} label="Greedy baseline (highest weight first, nearest stock)" />
            <div className="rounded-[3px] border border-rule px-4 py-3 text-[14px]">
              <div className="text-[13px] text-muted">Difference at {horizon} h</div>
              <div className="mt-1 h-display text-[40px] leading-none">
                {rec.data.improvement.additionalAssetsRestored > 0 ? "+" : ""}
                {rec.data.improvement.additionalAssetsRestored}
              </div>
              <p className="mt-1.5 text-[13px] text-ink-2">
                {rec.data.improvement.additionalAssetsRestored > 0
                  ? `The optimizer restores ${plural(optOnly.length, "asset")} the greedy rule misses${greedyOnly.length ? `, giving up ${greedyOnly.length}` : ""}.`
                  : rec.data.improvement.additionalWeightedValue > 0
                    ? `Same count, but higher-priority assets (+${num(rec.data.improvement.additionalWeightedValue, 2)} weighted value).`
                    : "Both plans restore the same assets at this horizon; scarcity is low."}{" "}
                {rec.data.nmcsAssets} assets are down for supply.
              </p>
            </div>
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-[minmax(0,4fr)_minmax(0,7fr)]">
            <Panel title="Lanes used" aside={`${lanes.length} lanes`} bodyClassName="p-2">
              <DepotMap depots={depots} lanes={lanes} compact />
            </Panel>
            <Panel
              title="Recommended transfers"
              aside={
                can("maintenance_planner") && transfers.length ? (
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={Boolean(applying && applying.done < applying.total)}
                    onClick={applyAll}
                  >
                    Apply all {transfers.length}
                  </Button>
                ) : null
              }
              bodyClassName="p-0"
            >
              {applying ? (
                <div
                  className={clsx(
                    "border-b border-rule px-4 py-2 text-[13px]",
                    applying.failed.length ? "text-nmcm" : "text-fmc",
                  )}
                  role="status"
                >
                  {applying.done < applying.total
                    ? `Applying ${applying.done + 1} of ${applying.total}…`
                    : `Applied ${applying.total - applying.failed.length} of ${applying.total} transfers. Work orders moved to parts in transit; see Activity.`}
                  {applying.failed.map((f) => (
                    <div key={f}>{f}</div>
                  ))}
                </div>
              ) : null}
              {transfers.length === 0 ? (
                <div className="px-4">
                  <Empty>No feasible transfers within {horizon} hours. Try a longer horizon.</Empty>
                </div>
              ) : (
                <div className="max-h-[560px] overflow-auto">
                  <table className="data-table">
                    <thead className="sticky top-0 bg-panel">
                      <tr>
                        <th>Part</th>
                        <th>Lane</th>
                        <th className="num">Qty</th>
                        <th className="num">Transit</th>
                        <th>Restores</th>
                        <th>
                          <span className="sr-only">Action</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {transfers.map((t, i) => (
                        <tr key={i}>
                          <td>
                            <div className="font-medium">{t.partNumber}</div>
                            <div className="text-[12px] text-muted">{t.nomenclature}</div>
                          </td>
                          <td className="whitespace-nowrap">
                            {t.originDepotId} to {t.destinationDepotId}
                          </td>
                          <td className="num">{t.quantity}</td>
                          <td className="num">{hours(t.transitHours)}</td>
                          <td className="whitespace-nowrap">
                            {t.assetId ? (
                              <Link href={`/assets/${t.assetId}`} className="underline-offset-2 hover:underline">
                                {t.assetId}
                              </Link>
                            ) : (
                              "–"
                            )}
                            <div className="text-[12px] text-muted">{t.workOrderId}</div>
                          </td>
                          <td className="text-right">
                            {can("maintenance_planner") ? (
                              <Button
                                size="sm"
                                onClick={() =>
                                  openAction({
                                    action: "transferPart",
                                    prefill: {
                                      part: t.partNumber,
                                      fromDepot: t.originDepotId,
                                      toDepot: t.destinationDepotId,
                                      quantity: t.quantity,
                                      ...(t.workOrderId ? { workOrder: t.workOrderId } : {}),
                                    },
                                  })
                                }
                              >
                                Review
                              </Button>
                            ) : null}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Panel>
          </div>
          {!can("maintenance_planner") ? (
            <p className="mt-3 text-[13px] text-muted">Switch to the maintenance planner persona to apply transfers.</p>
          ) : null}
        </>
      )}
    </div>
  );
}
