"use client";

import { StatusBar } from "@/components/ui/StatusBar";
import { pct } from "@/lib/format";
import { useFunction } from "@/lib/ontology/hooks";
import { STATUS_META, STATUSES, type Status } from "@/lib/status";

export interface FleetRollup {
  assetType: string | null;
  fleet: Record<Status, number> & { total: number; missionCapableRate: number };
  depots: (Record<Status, number> & {
    depotId: string;
    name: string;
    latitude: number;
    longitude: number;
    total: number;
    missionCapableRate: number;
    avgReadinessScore: number;
  })[];
}

/** The fleet's readiness on one line, at the top of every screen. */
export function ReadinessStrip() {
  const { data } = useFunction<FleetRollup>("fleetReadinessByDepot");
  const fleet = data?.fleet;
  return (
    <div className="flex min-w-0 flex-1 items-center gap-5">
      <div className="shrink-0">
        <div className="h-display text-[34px] leading-none" aria-live="polite">
          {fleet ? pct(fleet.missionCapableRate) : "––%"}
        </div>
        <div className="mt-0.5 text-[12px] text-muted">mission capable</div>
      </div>
      <div className="min-w-0 flex-1">
        <StatusBar counts={fleet ?? {}} height={22} showLabels />
        <ul className="mt-1.5 flex flex-wrap gap-x-4 gap-y-0.5 text-[12.5px] text-ink-2">
          {STATUSES.map((s) => (
            <li key={s} className="flex items-center gap-1.5" title={STATUS_META[s].label}>
              <span className="size-2 rounded-full" style={{ background: STATUS_META[s].color }} aria-hidden />
              <span className="font-semibold">{s}</span>
              <span className="hidden text-muted 2xl:inline">{STATUS_META[s].short.toLowerCase()}</span>
              <span className="font-medium">{fleet ? fleet[s] : "–"}</span>
            </li>
          ))}
          <li className="text-muted">{fleet ? `of ${fleet.total} assets` : ""}</li>
        </ul>
      </div>
    </div>
  );
}
