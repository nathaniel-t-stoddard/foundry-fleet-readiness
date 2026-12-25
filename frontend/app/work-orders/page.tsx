"use client";

import clsx from "clsx";
import Link from "next/link";
import { useState } from "react";
import { useUi } from "@/components/shell/ui-context";
import { Button } from "@/components/ui/Button";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { Empty, ErrorState, Loading } from "@/components/ui/States";
import { useAuth } from "@/lib/auth";
import { dateTime, num } from "@/lib/format";
import { useAggregate, useSearch } from "@/lib/ontology/hooks";
import { DEPOT_IDS, WORK_ORDER_STATUS } from "@/lib/status";

const QUEUES = ["awaiting_parts", "parts_in_transit", "open", "in_work"] as const;
const NEXT_ACTION: Record<string, { action: string; label: string }> = {
  awaiting_parts: { action: "transferPart", label: "Transfer part" },
  open: { action: "assignTechnician", label: "Assign technician" },
  in_work: { action: "completeWorkOrder", label: "Complete" },
};

export default function WorkOrdersPage() {
  const [queue, setQueue] = useState<(typeof QUEUES)[number]>("awaiting_parts");
  const [depot, setDepot] = useState("");
  const { can } = useAuth();
  const { openAction } = useUi();
  const counts = useAggregate("WorkOrder", ["status"], [{ op: "count" }], {
    isOpen: true,
    ...(depot ? { depotId: depot } : {}),
  });
  const countOf = (s: string) => (counts.data?.find((r) => r.group.status === s)?.$count as number | undefined) ?? 0;
  const { data, isLoading, error } = useSearch("WorkOrder", {
    where: { status: queue, ...(depot ? { depotId: depot } : {}) },
    orderBy: { priority: "asc", openedAt: "asc" },
    pageSize: 100,
  });
  const transfers = useSearch(
    "PartTransfer",
    { where: { status: "in_transit" }, orderBy: { eta: "asc" }, pageSize: 100 },
    queue === "parts_in_transit",
  );
  const next = NEXT_ACTION[queue];

  return (
    <div className="mx-auto max-w-[1500px]">
      <PageHeader
        title="Work orders"
        actions={
          <select
            aria-label="Depot"
            value={depot}
            onChange={(e) => setDepot(e.target.value)}
            className="h-9 rounded-[3px] border border-rule bg-panel px-2 text-sm"
          >
            <option value="">All depots</option>
            {DEPOT_IDS.map((d) => (
              <option key={d}>{d}</option>
            ))}
          </select>
        }
      >
        Open maintenance by stage. Each row's button runs the Ontology action for that stage, with its submission
        checks.
      </PageHeader>

      <div
        className="mb-4 grid grid-cols-2 gap-px overflow-hidden rounded-[3px] border border-rule bg-rule md:grid-cols-4"
        role="tablist"
        aria-label="Work order stage"
      >
        {QUEUES.map((s) => (
          <button
            key={s}
            type="button"
            role="tab"
            aria-selected={queue === s}
            onClick={() => setQueue(s)}
            className={clsx("px-4 py-3 text-left", queue === s ? "bg-ink text-panel" : "bg-panel hover:bg-[#eef1ed]")}
          >
            <div className="h-display text-[30px] leading-none">{counts.data ? num(countOf(s)) : "–"}</div>
            <div className={clsx("mt-1 text-[13px]", queue === s ? "text-[#c9d1cc]" : "text-muted")}>
              {WORK_ORDER_STATUS[s]}
            </div>
          </button>
        ))}
      </div>

      {queue === "parts_in_transit" ? (
        <Panel title="Transfers in transit" bodyClassName="p-0">
          {transfers.isLoading ? (
            <div className="px-4">
              <Loading />
            </div>
          ) : transfers.data?.data.length ? (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Transfer</th>
                  <th>Part</th>
                  <th>Lane</th>
                  <th className="num">Qty</th>
                  <th>Work order</th>
                  <th>ETA</th>
                  <th>Requested by</th>
                  <th>
                    <span className="sr-only">Action</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {transfers.data.data.map((t) => (
                  <tr key={t.transferId}>
                    <td className="font-medium">{t.transferId}</td>
                    <td>{t.partNumber}</td>
                    <td>
                      {t.originDepotId} to {t.destinationDepotId}
                    </td>
                    <td className="num">{t.quantity}</td>
                    <td>{t.workOrderId ?? "Stock"}</td>
                    <td>{dateTime(t.eta)}</td>
                    <td>{t.requestedBy}</td>
                    <td className="text-right">
                      {can("maintenance_planner") ? (
                        <Button
                          size="sm"
                          onClick={() =>
                            openAction({ action: "receivePartTransfer", prefill: { transfer: t.transferId } })
                          }
                        >
                          Receive
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <div className="px-4">
              <Empty>
                No transfers in transit. Plan one from the transfer planner or a work order waiting on parts.
              </Empty>
            </div>
          )}
        </Panel>
      ) : null}

      <Panel
        className={queue === "parts_in_transit" ? "mt-4" : ""}
        title={`${WORK_ORDER_STATUS[queue]}, highest priority first`}
        aside={data ? `${num(data.totalCount)} work orders${data.totalCount > 100 ? ", first 100 shown" : ""}` : null}
        bodyClassName="p-0"
      >
        {error ? (
          <div className="p-4">
            <ErrorState error={error} />
          </div>
        ) : null}
        {isLoading ? (
          <div className="px-4">
            <Loading />
          </div>
        ) : data?.data.length === 0 ? (
          <div className="px-4">
            <Empty>Nothing in this stage.</Empty>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Work order</th>
                  <th>Asset</th>
                  <th>Depot</th>
                  <th className="num">Priority</th>
                  <th>Type and fault</th>
                  <th>Awaiting part</th>
                  <th>Technician</th>
                  <th className="num">Age</th>
                  <th>
                    <span className="sr-only">Action</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {data?.data.map((w) => (
                  <tr key={w.workOrderId}>
                    <td className="font-medium">
                      {w.workOrderId}
                      {w.isLateArriving ? (
                        <div className="text-[12px] font-normal text-pmc-ink">late-arriving record</div>
                      ) : null}
                    </td>
                    <td className="whitespace-nowrap">
                      <Link href={`/assets/${w.assetId}`} className="underline-offset-2 hover:underline">
                        {w.assetId}
                      </Link>
                    </td>
                    <td>{w.depotId}</td>
                    <td className={clsx("num", w.priority === 1 && "font-semibold text-nmcm")}>P{w.priority}</td>
                    <td className="text-ink-2">
                      {w.workOrderType}, {w.faultCode ?? "no fault code"}
                    </td>
                    <td className="whitespace-nowrap">
                      {w.awaitingPartNumber ? `${w.awaitingPartNumber} × ${w.awaitingQty}` : "–"}
                    </td>
                    <td>{w.technicianId ?? "–"}</td>
                    <td className="num whitespace-nowrap">{num(w.ageDays, 0)} d</td>
                    <td className="text-right">
                      {next && can("maintenance_planner") ? (
                        <Button
                          size="sm"
                          onClick={() =>
                            openAction({
                              action: next.action,
                              prefill:
                                next.action === "transferPart"
                                  ? {
                                      workOrder: w.workOrderId,
                                      part: w.awaitingPartNumber,
                                      quantity: w.awaitingQty,
                                      toDepot: w.depotId,
                                    }
                                  : { workOrder: w.workOrderId },
                            })
                          }
                        >
                          {next.label}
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
  );
}
