"use client";

import clsx from "clsx";
import { geoAlbersUsa, geoPath } from "d3-geo";
import type { FeatureCollection, MultiLineString } from "geojson";
import { useEffect, useMemo, useRef, useState } from "react";
import { feature, mesh } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import usAtlas from "us-atlas/states-albers-10m.json";
import { pct } from "@/lib/format";
import { STATUS_META, STATUSES, type Status } from "@/lib/status";

export interface MapDepot {
  depotId: string;
  name: string;
  latitude: number;
  longitude: number;
  total: number;
  missionCapableRate: number;
  counts: Record<Status, number>;
}
export interface MapLane {
  from: string;
  to: string;
  label?: string;
}

// us-atlas "albers" files are pre-projected with this exact projection, so depots line up with states.
const projection = geoAlbersUsa().scale(1300).translate([487.5, 305]);
const topo = usAtlas as unknown as Topology<{ states: GeometryCollection; nation: GeometryCollection }>;
const path = geoPath();
const states = feature(topo, topo.objects.states) as unknown as FeatureCollection;
const borders = mesh(topo, topo.objects.states, (a, b) => a !== b) as MultiLineString;

function MiniBar({ counts }: { counts: Record<Status, number> }) {
  const total = STATUSES.reduce((sum, k) => sum + counts[k], 0) || 1;
  return (
    <div className="mt-1 flex h-[5px] gap-px overflow-hidden bg-rule-soft">
      {STATUSES.map((s) =>
        counts[s] ? (
          <div key={s} style={{ flexGrow: counts[s] / total, flexBasis: 0, background: STATUS_META[s].color }} />
        ) : null,
      )}
    </div>
  );
}

const VB = { x: 0, y: 30, w: 975, h: 560 };

export function DepotMap({
  depots,
  selected,
  onSelect,
  lanes = [],
  compact = false,
}: {
  depots: MapDepot[];
  selected?: string | null;
  onSelect?: (depotId: string | null) => void;
  lanes?: MapLane[];
  /** Small ID-only labels, for maps in narrow columns. */
  compact?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [widthPx, setWidthPx] = useState(800);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => entry && setWidthPx(entry.contentRect.width));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const points = useMemo(
    () =>
      Object.fromEntries(
        depots.map((d) => [d.depotId, projection([d.longitude, d.latitude]) ?? [0, 0]] as const),
      ) as Record<string, [number, number]>,
    [depots],
  );
  // Place each label right of its depot unless that would overlap a label already placed.
  // Label sizes are fixed in CSS pixels, so convert them to viewBox units at the rendered width.
  const labelPx = compact ? { w: 44, h: 24 } : { w: 92, h: 38 };
  const sides = useMemo(() => {
    const unit = VB.w / Math.max(widthPx, 1);
    const W = (labelPx.w + 14) * unit;
    const H = (labelPx.h + 4) * unit;
    const placed: { x: number; y: number }[] = [];
    const out: Record<string, "left" | "right"> = {};
    for (const d of [...depots].sort((a, b) => (points[a.depotId]?.[1] ?? 0) - (points[b.depotId]?.[1] ?? 0))) {
      const p = points[d.depotId];
      if (!p) continue;
      const right = { x: p[0] + 12, y: p[1] - H / 2 };
      const left = { x: p[0] - 12 - W, y: p[1] - H / 2 };
      const hits = (b: { x: number; y: number }) =>
        placed.some((o) => Math.abs(o.x - b.x) < W && Math.abs(o.y - b.y) < H);
      const side = right.x + W > VB.w || hits(right) ? (hits(left) ? "right" : "left") : "right";
      out[d.depotId] = side;
      placed.push(side === "right" ? right : left);
    }
    return out;
  }, [depots, points, widthPx, labelPx.w, labelPx.h]);

  return (
    <div className="relative" ref={box}>
      <svg viewBox={`${VB.x} ${VB.y} ${VB.w} ${VB.h}`} className="block h-auto w-full" aria-hidden>
        <g>
          {states.features.map((f, i) => (
            <path key={i} d={path(f) ?? undefined} fill="#dfe3de" />
          ))}
          <path d={path(borders) ?? undefined} fill="none" stroke="#f7f8f6" strokeWidth={1} />
        </g>
        <g>
          {lanes.map((l, i) => {
            const a = points[l.from];
            const b = points[l.to];
            if (!a || !b) return null;
            const mx = (a[0] + b[0]) / 2;
            const my = (a[1] + b[1]) / 2 - Math.hypot(b[0] - a[0], b[1] - a[1]) * 0.18;
            return (
              <path
                key={i}
                d={`M${a[0]},${a[1]} Q${mx},${my} ${b[0]},${b[1]}`}
                fill="none"
                stroke="var(--color-nmcs)"
                strokeWidth={2.5}
                strokeDasharray="6 4"
                opacity={0.85}
              />
            );
          })}
        </g>
        <g>
          {depots.map((d) => {
            const p = points[d.depotId];
            if (!p) return null;
            const isSel = selected === d.depotId;
            return (
              <g key={d.depotId}>
                <circle
                  cx={p[0]}
                  cy={p[1]}
                  r={7}
                  fill={isSel ? "var(--color-ink)" : "var(--color-panel)"}
                  stroke="var(--color-ink)"
                  strokeWidth={2}
                />
                <circle cx={p[0]} cy={p[1]} r={2.5} fill={isSel ? "var(--color-panel)" : "var(--color-ink)"} />
              </g>
            );
          })}
        </g>
      </svg>
      {depots.map((d) => {
        const p = points[d.depotId];
        if (!p) return null;
        const isSel = selected === d.depotId;
        const left = ((p[0] - VB.x) / VB.w) * 100;
        const top = ((p[1] - VB.y) / VB.h) * 100;
        const flip = sides[d.depotId] === "left";
        return (
          <button
            key={d.depotId}
            type="button"
            aria-pressed={isSel}
            aria-label={`${d.name}: ${pct(d.missionCapableRate)} mission capable`}
            onClick={() => onSelect?.(isSel ? null : d.depotId)}
            className={clsx(
              "absolute -translate-y-1/2 rounded-[2px] border px-1.5 py-1 text-left",
              compact ? "w-[44px] py-0.5" : "w-[92px]",
              isSel ? "border-ink bg-ink text-panel" : "border-rule bg-panel hover:border-ink-2",
              !onSelect && "pointer-events-none",
            )}
            style={
              flip
                ? { right: `calc(${100 - left}% + 12px)`, top: `${top}%` }
                : { left: `calc(${left}% + 12px)`, top: `${top}%` }
            }
          >
            {compact ? (
              <span className="h-display block text-center text-[14px] leading-none">{d.depotId}</span>
            ) : (
              <>
                <span className="flex items-baseline justify-between">
                  <span className="h-display text-[15px] leading-none">{d.depotId}</span>
                  <span className="text-[12px] font-semibold">{pct(d.missionCapableRate)}</span>
                </span>
                <MiniBar counts={d.counts} />
              </>
            )}
          </button>
        );
      })}
    </div>
  );
}
