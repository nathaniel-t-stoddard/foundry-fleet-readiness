"use client";

import clsx from "clsx";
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
        <div className="h-display min-w-[4ch] text-[34px] leading-none tabular-nums" aria-live="polite">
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
              {/* Fixed width so the legend doesn't reflow (and the top bar grow) when the counts arrive. */}
              <span className="inline-block min-w-[3ch] font-medium tabular-nums">{fleet ? fleet[s] : "–"}</span>
            </li>
          ))}
          {/* Always rendered, hidden while loading, so its space is reserved from the first paint. */}
          <li className={clsx("text-muted", !fleet && "invisible")} aria-hidden={!fleet || undefined}>
            of <span className="inline-block min-w-[3ch] tabular-nums">{fleet ? fleet.total : "–"}</span> assets
          </li>
        </ul>
      </div>
    </div>
  );
}
