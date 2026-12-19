"use client";

import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { PageHeader } from "@/components/ui/PageHeader";
import { Panel } from "@/components/ui/Panel";
import { Empty, ErrorState, Loading } from "@/components/ui/States";
import { StatusChip } from "@/components/ui/StatusChip";
import { num } from "@/lib/format";
import { useSearch } from "@/lib/ontology/hooks";
import type { OrderBy, Where } from "@/lib/ontology/types";
import { ASSET_TYPES, DEPOT_IDS as DEPOTS, STATUS_META, STATUSES } from "@/lib/status";

const SORTS: Record<string, { label: string; orderBy: OrderBy }> = {
  score: { label: "Lowest readiness score", orderBy: { readinessScore: "asc" } },
  weight: { label: "Highest mission weight", orderBy: { missionPriorityWeight: "desc" } },
  down: { label: "Longest down", orderBy: { daysDown: "desc" } },
  id: { label: "Asset ID", orderBy: { assetId: "asc" } },
};
const PAGE = 50;

export function AssetsView() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const [q, setQ] = useState(params.get("q") ?? "");
  const status = params.get("status") ?? "";
  const depot = params.get("depot") ?? "";
  const type = params.get("type") ?? "";
  const sort = params.get("sort") ?? "score";
  const mismatch = params.get("mismatch") === "1";

  const set = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  };
  // Debounce the search box into the URL; the URL is the source of truth for every filter.
  // biome-ignore lint/correctness/useExhaustiveDependencies: only the typed text should restart the debounce
  useEffect(() => {
    const h = setTimeout(() => {
      if ((params.get("q") ?? "") !== q.trim().toUpperCase()) set("q", q.trim().toUpperCase());
    }, 300);
    return () => clearTimeout(h);
  }, [q]);

  const where: Where = {
    ...(status ? { readinessStatus: status } : {}),
    ...(depot ? { depotId: depot } : {}),
    ...(type ? { assetType: type } : {}),
    ...(mismatch ? { statusMismatch: true } : {}),
    ...(params.get("q") ? { assetId: { $startsWith: params.get("q") } } : {}),
  };
  // Page tokens belong to one filter combination; a new combination starts again at page one.
  const filterKey = JSON.stringify([where, sort]);
  const [paging, setPaging] = useState<{ key: string; tokens: (string | undefined)[] }>({
    key: filterKey,
    tokens: [undefined],
  });
  const pageTokens = paging.key === filterKey ? paging.tokens : [undefined];
  const setPageTokens = (f: (t: (string | undefined)[]) => (string | undefined)[]) =>
    setPaging({ key: filterKey, tokens: f(pageTokens) });
  const pageToken = pageTokens[pageTokens.length - 1];
  const { data, isLoading, error } = useSearch("Asset", {
    where,
    orderBy: SORTS[sort]?.orderBy ?? SORTS.score!.orderBy,
    pageSize: PAGE,
    ...(pageToken ? { pageToken } : {}),
  });
  const pageIndex = pageTokens.length - 1;

  const select = "h-9 rounded-[3px] border border-rule bg-panel px-2 text-sm";
  return (
    <div className="mx-auto max-w-[1500px]">
      <PageHeader title="Assets">
        Every serialized asset with its derived readiness code and score. The score starts from the status and subtracts
        reliability, fault-trend and overdue-maintenance penalties.
      </PageHeader>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Asset ID starts with…"
          aria-label="Search by asset ID"
          className="h-9 w-56 rounded-[3px] border border-rule bg-white px-2.5 text-sm"
        />
        <select
          aria-label="Readiness status"
          value={status}
          onChange={(e) => set("status", e.target.value)}
          className={select}
        >
          <option value="">Any status</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s} {STATUS_META[s].short.toLowerCase()}
            </option>
          ))}
        </select>
        <select aria-label="Depot" value={depot} onChange={(e) => set("depot", e.target.value)} className={select}>
          <option value="">Any depot</option>
          {DEPOTS.map((d) => (
            <option key={d}>{d}</option>
          ))}
        </select>
        <select
          aria-label="Equipment type"
          value={type}
          onChange={(e) => set("type", e.target.value)}
          className={select}
        >
          <option value="">Any equipment</option>
          {Object.entries(ASSET_TYPES).map(([k, v]) => (
            <option key={k} value={k}>
              {k} {v.toLowerCase()}
            </option>
          ))}
        </select>
        <select aria-label="Sort" value={sort} onChange={(e) => set("sort", e.target.value)} className={select}>
          {Object.entries(SORTS).map(([k, v]) => (
            <option key={k} value={k}>
              {v.label}
            </option>
          ))}
        </select>
        <label className="ml-1 flex items-center gap-1.5 text-sm">
          <input type="checkbox" checked={mismatch} onChange={(e) => set("mismatch", e.target.checked ? "1" : "")} />
          Reported status disagrees
        </label>
      </div>
      <Panel
        bodyClassName="p-0"
        title={data ? `${num(data.totalCount)} assets` : "Assets"}
        aside={
          data && data.totalCount > PAGE ? (
            <span className="flex items-center gap-3">
              <span>
                {pageIndex * PAGE + 1}–{Math.min((pageIndex + 1) * PAGE, data.totalCount)}
              </span>
              <button
                type="button"
                className="underline disabled:no-underline disabled:opacity-40"
                disabled={pageIndex === 0}
                onClick={() => setPageTokens((t) => t.slice(0, -1))}
              >
                Previous
              </button>
              <button
                type="button"
                className="underline disabled:no-underline disabled:opacity-40"
                disabled={!data.nextPageToken}
                onClick={() => setPageTokens((t) => [...t, data.nextPageToken ?? undefined])}
              >
                Next
              </button>
            </span>
          ) : null
        }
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
            <Empty>No assets match these filters.</Empty>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Asset</th>
                  <th>Equipment</th>
                  <th>Depot</th>
                  <th>Derived</th>
                  <th>Reported</th>
                  <th className="num">Score</th>
                  <th className="num">Open work orders</th>
                  <th className="num">Days down</th>
                  <th className="num">Mission weight</th>
                </tr>
              </thead>
              <tbody>
                {data?.data.map((a) => (
                  <tr key={a.assetId}>
                    <td>
                      <Link href={`/assets/${a.assetId}`} className="font-medium underline-offset-2 hover:underline">
                        {a.assetId}
                      </Link>
                      <div className="text-[12px] text-muted">{a.serialNumber}</div>
                    </td>
                    <td className="text-ink-2">{a.assetTypeName}</td>
                    <td>{a.depotId}</td>
                    <td>
                      <StatusChip status={a.readinessStatus} size="sm" />
                    </td>
                    <td className={a.statusMismatch ? "font-medium text-nmcm" : "text-muted"}>{a.reportedStatus}</td>
                    <td className="num font-semibold">{num(a.readinessScore, 1)}</td>
                    <td className="num">{a.openWorkOrderCount ?? 0}</td>
                    <td className="num">{a.daysDown ? num(a.daysDown, 0) : "–"}</td>
                    <td className="num">{num(a.missionPriorityWeight, 2)}</td>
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
