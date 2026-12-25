"use client";

import Link from "next/link";
import { useState } from "react";
import { type ScoreBreakdown, ScoreWaterfall } from "@/components/charts/ScoreWaterfall";
import { useUi } from "@/components/shell/ui-context";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { Empty, ErrorState, Loading } from "@/components/ui/States";
import { StatusChip } from "@/components/ui/StatusChip";
import { useAuth } from "@/lib/auth";
import { date, dateTime, hours, num, pct } from "@/lib/format";
import { useFunction, useLinks, useObject } from "@/lib/ontology/hooks";
import type { WorkOrder } from "@/lib/ontology/types";
import { STATUSES, WORK_ORDER_STATUS } from "@/lib/status";

const METER: Record<string, string> = {
  miles: "Odometer, miles",
  flight_hours: "Flight hours",
  engine_hours: "Engine hours",
};

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-[12.5px] text-muted">{label}</dt>
      <dd className="truncate text-[15px] font-medium">{children}</dd>
    </div>
  );
}

function WhatIf({ assetId, current }: { assetId: string; current: ScoreBreakdown }) {
  const [overrides, setOverrides] = useState<Record<string, number | string>>({});
  const active = Object.keys(overrides).length > 0;
  const whatIf = useFunction<ScoreBreakdown>("readinessScore", { assetId, overrides }, active);
  const inputs = current.inputs as ScoreBreakdown["inputs"] & {
    mtbfRatio: number | null;
    faultTrendRatio: number | null;
    pmOverdueDays: number | null;
  };
  const v = (k: string, fallback: number | string | null) => overrides[k] ?? fallback ?? "";
  const setNum = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setOverrides((o) => ({ ...o, [k]: Number(e.target.value) }));
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 text-[13px]">
        <label className="flex flex-col gap-1">
          <span className="text-muted">Status</span>
          <select
            value={String(v("status", inputs.status))}
            onChange={(e) => setOverrides((o) => ({ ...o, status: e.target.value }))}
            className="h-8 rounded-[3px] border border-rule bg-white px-2"
          >
            {STATUSES.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-muted">
            PM overdue, days: {num(Number(v("pmOverdueDays", inputs.pmOverdueDays)), 0)}
          </span>
          <input
            type="range"
            min={0}
            max={60}
            step={1}
            value={Number(v("pmOverdueDays", inputs.pmOverdueDays))}
            onChange={setNum("pmOverdueDays")}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-muted">MTBF vs fleet: {num(Number(v("mtbfRatio", inputs.mtbfRatio)), 2)}×</span>
          <input
            type="range"
            min={0.3}
            max={1.5}
            step={0.05}
            value={Number(v("mtbfRatio", inputs.mtbfRatio ?? 1))}
            onChange={setNum("mtbfRatio")}
          />
        </label>
        <label className="flex flex-col gap-1">
          <span className="text-muted">
            Fault trend: {num(Number(v("faultTrendRatio", inputs.faultTrendRatio)), 2)}×
          </span>
          <input
            type="range"
            min={0.5}
            max={2.5}
            step={0.05}
            value={Number(v("faultTrendRatio", inputs.faultTrendRatio ?? 1))}
            onChange={setNum("faultTrendRatio")}
          />
        </label>
      </div>
      {active && whatIf.data ? (
        <div>
          <ScoreWaterfall b={whatIf.data} compare={current} />
          <p className="mt-2 text-[13px] text-ink-2">
            What-if score {num(whatIf.data.score, 1)} vs {num(current.score, 1)} today (
            {whatIf.data.score >= current.score ? "+" : ""}
            {num(whatIf.data.score - current.score, 1)}). Nothing is saved.
          </p>
          <Button size="sm" variant="ghost" className="mt-1" onClick={() => setOverrides({})}>
            Reset
          </Button>
        </div>
      ) : (
        <p className="text-[13px] text-muted">
          Move a control to see how the score would change. This calls the readinessScore Function with overrides and
          saves nothing.
        </p>
      )}
    </div>
  );
}

export function Asset360({ assetId }: { assetId: string }) {
  const { can } = useAuth();
  const { openAction, openCopilot } = useUi();
  const asset = useObject("Asset", assetId);
  const score = useFunction<ScoreBreakdown>("readinessScore", { assetId });
  const wos = useLinks<WorkOrder>("Asset", assetId, "workOrders", 300);
  const [showClosed, setShowClosed] = useState(false);

  if (asset.error) return <ErrorState error={asset.error} />;
  const a = asset.data;
  if (!a) return <Loading label="Loading asset" />;
  const all = [...(wos.data?.data ?? [])].sort((x, y) => (y.openedAt ?? "").localeCompare(x.openedAt ?? ""));
  const open = all.filter((w) => w.isOpen);
  const closed = all.filter((w) => !w.isOpen);

  return (
    <div className="mx-auto max-w-[1500px]">
      <div className="mb-1 text-[13px] text-muted">
        <Link href="/assets" className="underline">
          Assets
        </Link>{" "}
        / {a.depotId}
      </div>
      <PageHeader
        title={a.assetId}
        actions={
          <>
            <Button
              onClick={() =>
                openCopilot(`Why is ${a.assetId} ${a.readinessStatus}, and what would restore it fastest?`)
              }
            >
              Ask the copilot
            </Button>
            {can("maintenance_planner") ? (
              <Button
                variant="primary"
                onClick={() => openAction({ action: "createWorkOrder", prefill: { asset: a.assetId } })}
              >
                Create work order
              </Button>
            ) : null}
            {can("commander") ? (
              <Button onClick={() => openAction({ action: "updateAssetStatus", prefill: { asset: a.assetId } })}>
                Override reported status
              </Button>
            ) : null}
          </>
        }
      >
        {a.assetTypeName}, serial {a.serialNumber}, in service since {date(a.inServiceDate)}.
      </PageHeader>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,4fr)_minmax(0,5fr)]">
        <div className="space-y-4">
          <Panel title="Readiness">
            <div className="flex items-center gap-4">
              <StatusChip status={a.readinessStatus} size="lg" />
              <div className="text-[13.5px] text-ink-2">
                {a.missionCapable
                  ? "Mission capable"
                  : `Not mission capable for ${num(a.daysDown, 0)} days, since ${dateTime(a.downSince)}`}
              </div>
            </div>
            {a.statusMismatch ? (
              <p className="mt-3 rounded-[3px] bg-nmcm-wash px-3 py-2 text-[13px] text-nmcm">
                The maintenance system reports {a.reportedStatus}, but open work orders indicate {a.readinessStatus}.
              </p>
            ) : null}
            <dl className="mt-4 grid grid-cols-3 gap-x-4 gap-y-3">
              <Fact label="Open work orders">{a.openWorkOrderCount ?? 0}</Fact>
              <Fact label="Waiting on parts">{a.openAwaitingParts ?? 0}</Fact>
              <Fact label="Mission weight">{num(a.missionPriorityWeight, 2)}</Fact>
              <Fact label="MTBF">{hours(a.mtbfHours)}</Fact>
              <Fact label="MTTR">{hours(a.mttrHours)}</Fact>
              <Fact label="Hours, last 30 days">{num(a.opHours30d, 0)}</Fact>
              <Fact label={METER[a.meterType ?? ""] ?? "Meter reading"}>{num(a.meterReading, 0)}</Fact>
              <Fact label="Mission demand, 14 days">{a.missionDemand14d ?? 0}</Fact>
              <Fact label="Fleet shortfall">{a.missionShortfall ?? 0}</Fact>
            </dl>
          </Panel>
          <Panel title="Readiness score" aside="readinessScore Function">
            {score.data ? <ScoreWaterfall b={score.data} /> : <Loading />}
          </Panel>
          {score.data ? (
            <Panel title="What if">
              <WhatIf assetId={a.assetId} current={score.data} />
            </Panel>
          ) : null}
        </div>

        <Panel
          title={`Work orders (${open.length} open)`}
          aside={
            <label className="flex items-center gap-1.5">
              <input type="checkbox" checked={showClosed} onChange={(e) => setShowClosed(e.target.checked)} />
              Show {closed.length} closed
            </label>
          }
          bodyClassName="p-0"
        >
          {wos.isLoading ? (
            <div className="px-4">
              <Loading />
            </div>
          ) : open.length === 0 && !showClosed ? (
            <div className="px-4">
              <Empty>No open work orders. This asset is fully mission capable unless a commander overrides it.</Empty>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Work order</th>
                    <th>Status</th>
                    <th>Awaiting part</th>
                    <th>
                      <span className="sr-only">Action</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {(showClosed ? all : open).map((w) => (
                    <tr key={w.workOrderId} className={w.isOpen ? "" : "text-muted"}>
                      <td className="whitespace-normal">
                        <div className="font-medium whitespace-nowrap">{w.workOrderId}</div>
                        <div className="text-[12px] text-muted">
                          P{w.priority} {w.workOrderType}
                          {w.faultCode ? `, ${w.faultCode}` : ""}
                        </div>
                      </td>
                      <td className="whitespace-nowrap">
                        {WORK_ORDER_STATUS[w.status ?? ""] ?? w.status}
                        <div className="text-[12px] text-muted">opened {date(w.openedAt)}</div>
                      </td>
                      <td className="whitespace-nowrap">
                        {w.awaitingPartNumber ?? "–"}
                        {w.awaitingPartNumber ? (
                          <div className="text-[12px] text-muted">quantity {w.awaitingQty}</div>
                        ) : null}
                      </td>
                      <td className="text-right whitespace-nowrap">
                        {w.isOpen && can("maintenance_planner") ? (
                          w.status === "awaiting_parts" ? (
                            <Button
                              size="sm"
                              onClick={() =>
                                openAction({
                                  action: "transferPart",
                                  prefill: {
                                    workOrder: w.workOrderId,
                                    part: w.awaitingPartNumber,
                                    quantity: w.awaitingQty,
                                    toDepot: w.depotId,
                                  },
                                })
                              }
                            >
                              Transfer
                            </Button>
                          ) : w.status === "open" ? (
                            <Button
                              size="sm"
                              onClick={() =>
                                openAction({ action: "assignTechnician", prefill: { workOrder: w.workOrderId } })
                              }
                            >
                              Assign
                            </Button>
                          ) : w.status === "in_work" ? (
                            <Button
                              size="sm"
                              onClick={() =>
                                openAction({ action: "completeWorkOrder", prefill: { workOrder: w.workOrderId } })
                              }
                            >
                              Complete
                            </Button>
                          ) : null
                        ) : null}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <p className="border-t border-rule-soft px-4 py-2 text-[12.5px] text-muted">
            Mean time between failures is {pct(a.mtbfRatio ?? null)} of the fleet average for this equipment type.
          </p>
        </Panel>
      </div>
    </div>
  );
}
