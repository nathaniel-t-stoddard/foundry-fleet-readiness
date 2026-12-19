"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { DepotMap, type MapDepot } from "@/components/map/DepotMap";
import type { FleetRollup } from "@/components/shell/ReadinessStrip";
import { useUi } from "@/components/shell/ui-context";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { Empty, ErrorState, Loading } from "@/components/ui/States";
import { StatusBar } from "@/components/ui/StatusBar";
import { dateTime, num, pct } from "@/lib/format";
import { useFunction, useSearch } from "@/lib/ontology/hooks";
import { ASSET_TYPES } from "@/lib/status";

export default function ReadinessPage() {
  const [assetType, setAssetType] = useState<string>("");
  const [depot, setDepot] = useState<string | null>(null);
  const { openCopilot } = useUi();
  const rollup = useFunction<FleetRollup>("fleetReadinessByDepot", assetType ? { assetType } : {});
  const depotWhere = depot ? { depotId: depot } : {};
  const holds = useSearch("Asset", {
    where: { readinessStatus: "NMCS", ...depotWhere, ...(assetType ? { assetType } : {}) },
    orderBy: { missionPriorityWeight: "desc" },
    pageSize: 8,
    select: [
      "assetId",
      "assetType",
      "depotId",
      "readinessStatus",
      "missionPriorityWeight",
      "daysDown",
      "awaitingPartsQty",
    ],
  });
  const missions = useSearch("Mission", {
    where: { shortfall: { $gt: 0 }, ...depotWhere, ...(assetType ? { assetTypeRequired: assetType } : {}) },
    orderBy: { priority: "asc" },
    pageSize: 8,
  });
  const mismatches = useSearch("Asset", {
    where: { statusMismatch: true, ...depotWhere },
    pageSize: 1,
    select: ["assetId"],
  });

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
  const worst = [...depots].sort((a, b) => a.missionCapableRate - b.missionCapableRate)[0];

  return (
    <div className="mx-auto max-w-[1500px]">
      <PageHeader
        title="Readiness by depot"
        actions={
          <label className="flex items-center gap-2 text-[13px] text-muted">
            Equipment
            <select
              value={assetType}
              onChange={(e) => setAssetType(e.target.value)}
              className="h-9 rounded-[3px] border border-rule bg-panel px-2 text-sm text-ink"
            >
              <option value="">All types</option>
              {Object.entries(ASSET_TYPES).map(([k, v]) => (
                <option key={k} value={k}>
                  {k} {v.toLowerCase()}
                </option>
              ))}
            </select>
          </label>
        }
      >
        {worst
          ? `${worst.name} has the lowest mission-capable rate at ${pct(worst.missionCapableRate)}. Select a depot to focus the lists below.`
          : "Mission-capable rate and readiness codes for every depot."}
      </PageHeader>

      {rollup.error ? <ErrorState error={rollup.error} /> : null}
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Panel
          title="Depots"
          aside={
            depot ? (
              <button type="button" className="underline" onClick={() => setDepot(null)}>
                Show all depots
              </button>
            ) : (
              "Select a depot"
            )
          }
          bodyClassName="p-2"
        >
          {rollup.isLoading ? <Loading /> : <DepotMap depots={depots} selected={depot} onSelect={setDepot} />}
        </Panel>
        <Panel title="Depot breakdown" bodyClassName="overflow-x-auto p-0">
          <table className="data-table">
            <thead>
              <tr>
                <th>Depot</th>
                <th className="w-[34%]">Readiness codes</th>
                <th className="num">Capable</th>
                <th className="num">Avg score</th>
              </tr>
            </thead>
            <tbody>
              {(rollup.data?.depots ?? []).map((d) => (
                <tr
                  key={d.depotId}
                  className={depot === d.depotId ? "bg-rule-soft" : "cursor-pointer"}
                  onClick={() => setDepot(depot === d.depotId ? null : d.depotId)}
                >
                  <td title={d.name}>
                    <div className="font-semibold">{d.depotId}</div>
                    <div className="max-w-[140px] truncate text-[12.5px] text-muted">
                      {d.name.replace(/ (Depot|Center)$/, "")}
                    </div>
                  </td>
                  <td>
                    <StatusBar counts={d} height={12} />
                    <div className="mt-1 text-[12px] whitespace-nowrap text-muted">
                      {d.NMCM + d.NMCS} of {d.total} not capable
                    </div>
                  </td>
                  <td className="num font-semibold">{pct(d.missionCapableRate)}</td>
                  <td className="num">{num(d.avgReadinessScore, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2 2xl:grid-cols-[1.2fr_1fr_0.7fr]">
        <Panel
          title="Supply holds, highest mission weight first"
          aside={
            <Link href="/planner" className="underline">
              Plan transfers
            </Link>
          }
          bodyClassName="p-0"
        >
          {holds.isLoading ? (
            <div className="px-4">
              <Loading />
            </div>
          ) : holds.data?.data.length ? (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Asset</th>
                  <th>Depot</th>
                  <th className="num">Mission weight</th>
                  <th className="num">Days down</th>
                  <th className="num">Parts awaited</th>
                </tr>
              </thead>
              <tbody>
                {holds.data.data.map((a) => (
                  <tr key={a.assetId}>
                    <td>
                      <Link href={`/assets/${a.assetId}`} className="font-medium underline-offset-2 hover:underline">
                        {a.assetId}
                      </Link>
                    </td>
                    <td>{a.depotId}</td>
                    <td className="num">{num(a.missionPriorityWeight, 2)}</td>
                    <td className="num">{num(a.daysDown, 0)}</td>
                    <td className="num">{a.awaitingPartsQty ?? "–"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="px-4">
              <Empty>No assets are waiting on parts here.</Empty>
            </div>
          )}
        </Panel>
        <Panel title="Missions short of capable assets" bodyClassName="p-0">
          {missions.isLoading ? (
            <div className="px-4">
              <Loading />
            </div>
          ) : missions.data?.data.length ? (
            <ul className="divide-y divide-rule-soft">
              {missions.data.data.map((m) => (
                <li key={m.missionId} className="flex items-center justify-between gap-3 px-4 py-2.5">
                  <div className="min-w-0">
                    <div className="truncate font-medium">
                      {m.name} <span className="text-muted">P{m.priority}</span>
                    </div>
                    <div className="text-[12.5px] text-muted">
                      {m.depotId}, {m.assetTypeRequired}, starts {dateTime(m.startAt)}
                    </div>
                  </div>
                  <div className="shrink-0 text-right">
                    <div className="h-display text-[20px] text-nmcm">−{m.shortfall}</div>
                    <div className="text-[12px] text-muted">
                      {m.mcAvailable} of {m.qtyRequired}
                    </div>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <div className="px-4">
              <Empty>Every mission in the next two weeks has enough capable assets.</Empty>
            </div>
          )}
        </Panel>
        <Panel title="Reported vs derived status">
          <div className="h-display text-[40px]">{mismatches.data?.totalCount ?? "–"}</div>
          <p className="mt-1 text-[13.5px] text-ink-2">
            assets whose CMMS-reported status disagrees with the status derived from open work orders.
          </p>
          <div className="mt-3 flex flex-col items-start gap-2">
            <Link href="/assets?mismatch=1" className="text-sm underline">
              Review them
            </Link>
            <Button
              size="sm"
              onClick={() =>
                openCopilot("Which assets have a reported status that disagrees with the derived status, and why?")
              }
            >
              Ask the copilot why
            </Button>
          </div>
        </Panel>
      </div>
    </div>
  );
}
