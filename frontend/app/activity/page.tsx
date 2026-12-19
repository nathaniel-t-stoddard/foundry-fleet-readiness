"use client";

import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { useState } from "react";
import { fmtValue } from "@/components/actions/ActionDialog";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { Empty, ErrorState, Loading } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { dateTime } from "@/lib/format";
import { useOntologyMeta } from "@/lib/ontology/hooks";
import type { ObjectEdit } from "@/lib/ontology/types";

interface LogEntry {
  id: number;
  actionType: string;
  user: string;
  parameters: Record<string, unknown>;
  status: "APPLIED" | "REJECTED" | "FAILED";
  edits: ObjectEdit[] | null;
  message: string | null;
  origin: string;
  createdAt: string;
}

const ORIGIN: Record<string, string> = { ui: "App", "copilot-proposal": "Copilot proposal", api: "API" };

export default function ActivityPage() {
  const { ready } = useAuth();
  const [actionType, setActionType] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const meta = useOntologyMeta();
  const log = useQuery<{ data: LogEntry[] }>({
    queryKey: ["action-log", actionType],
    queryFn: () => api(`/api/v2/ontology/actions/log?limit=200${actionType ? `&actionType=${actionType}` : ""}`),
    enabled: ready,
    refetchInterval: 15_000,
  });
  const name = (a: string) => meta.data?.actionTypes.find((t) => t.apiName === a)?.displayName ?? a;

  return (
    <div className="mx-auto max-w-[1200px]">
      <PageHeader
        title="Activity"
        actions={
          <select
            aria-label="Action type"
            value={actionType}
            onChange={(e) => setActionType(e.target.value)}
            className="h-9 rounded-[3px] border border-rule bg-panel px-2 text-sm"
          >
            <option value="">All actions</option>
            {meta.data?.actionTypes.map((a) => (
              <option key={a.apiName} value={a.apiName}>
                {a.displayName}
              </option>
            ))}
          </select>
        }
      >
        Every action submitted against the Ontology, including rejected ones, with who submitted it, where it came from
        and exactly which objects changed.
      </PageHeader>
      <Panel bodyClassName="p-0">
        {log.error ? (
          <div className="p-4">
            <ErrorState error={log.error} />
          </div>
        ) : null}
        {log.isLoading ? (
          <div className="px-4">
            <Loading />
          </div>
        ) : !log.data?.data.length ? (
          <div className="px-4">
            <Empty>No actions yet. Apply one from a work order, the transfer planner or a copilot proposal.</Empty>
          </div>
        ) : (
          <ul className="divide-y divide-rule-soft">
            {log.data.data.map((e) => (
              <li key={e.id}>
                <button
                  type="button"
                  onClick={() => setOpen(open === e.id ? null : e.id)}
                  aria-expanded={open === e.id}
                  className="grid w-full grid-cols-[110px_1fr_auto] items-baseline gap-4 px-4 py-2.5 text-left hover:bg-[#eef1ed]"
                >
                  <span className="text-[13px] text-muted">{dateTime(e.createdAt)}</span>
                  <span>
                    <span className="font-medium">{name(e.actionType)}</span>{" "}
                    <span className="text-ink-2">
                      {Object.entries(e.parameters)
                        .filter(([k]) => !["notes", "justification"].includes(k))
                        .map(([k, v]) => `${k} ${String(v)}`)
                        .join(", ")}
                    </span>
                    <span className="block text-[12.5px] text-muted">
                      {e.user}, {ORIGIN[e.origin] ?? e.origin}
                      {e.status === "APPLIED" ? `, ${e.edits?.length ?? 0} objects changed` : ""}
                    </span>
                  </span>
                  <span className={clsx("text-[13px] font-medium", e.status === "APPLIED" ? "text-fmc" : "text-nmcm")}>
                    {e.status === "APPLIED" ? "Applied" : e.status === "REJECTED" ? "Rejected" : "Failed"}
                  </span>
                </button>
                {open === e.id ? (
                  <div className="space-y-2 bg-plate/50 px-4 pb-3 pl-[142px] text-[13px]">
                    {e.message ? <p className="text-nmcm">{e.message}</p> : null}
                    {e.edits?.map((ed, i) => (
                      <div key={i}>
                        <div className="font-medium">
                          {ed.type === "addObject" ? "Created" : "Updated"} {ed.objectType} {ed.primaryKey}
                        </div>
                        <table className="mt-1 text-[12.5px]">
                          <tbody>
                            {ed.changedProperties.map((p) => (
                              <tr key={p}>
                                <td className="pr-4 text-muted">{p}</td>
                                <td className="pr-3 text-muted line-through decoration-rule">
                                  {ed.before ? fmtValue(ed.before[p]) : ""}
                                </td>
                                <td>{fmtValue(ed.after[p])}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    ))}
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}
