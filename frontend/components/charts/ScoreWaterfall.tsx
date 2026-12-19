import { num } from "@/lib/format";
import { isStatus, STATUS_META } from "@/lib/status";

export interface ScoreBreakdown {
  score: number;
  statusBase: number;
  reliabilityPenalty: number;
  faultTrendPenalty: number;
  pmOverduePenalty: number;
  inputs: { status: string };
}

/** Horizontal waterfall: status base, minus each penalty, equals the score. */
export function ScoreWaterfall({ b, compare }: { b: ScoreBreakdown; compare?: ScoreBreakdown | undefined }) {
  const color = isStatus(b.inputs.status) ? STATUS_META[b.inputs.status].color : "var(--color-ink)";
  const steps = [
    {
      label: `Base (${b.inputs.status})`,
      hint: "Starting points for the derived readiness status",
      value: b.statusBase,
      kind: "base" as const,
    },
    {
      label: "Reliability",
      hint: "Mean time between failures vs the fleet average for this type",
      value: -b.reliabilityPenalty,
      kind: "pen" as const,
    },
    {
      label: "Fault trend",
      hint: "Faults in the last 90 days vs the prior 90",
      value: -b.faultTrendPenalty,
      kind: "pen" as const,
    },
    {
      label: "PM overdue",
      hint: "Days preventive maintenance is overdue",
      value: -b.pmOverduePenalty,
      kind: "pen" as const,
    },
  ];
  let running = 0;
  const x = (v: number) => `${Math.max(0, Math.min(100, v))}%`;
  return (
    <div className="space-y-1.5">
      <p className="sr-only">
        Readiness score {num(b.score, 1)}: status base {num(b.statusBase, 0)}, minus reliability{" "}
        {num(b.reliabilityPenalty, 1)}, fault trend {num(b.faultTrendPenalty, 1)} and overdue maintenance{" "}
        {num(b.pmOverduePenalty, 1)}.
      </p>
      {steps.map((s) => {
        const start = s.kind === "base" ? 0 : running + s.value;
        const width = Math.abs(s.value);
        if (s.kind === "base") running = s.value;
        else running += s.value;
        return (
          <div key={s.label} className="grid grid-cols-[112px_1fr_44px] items-center gap-3 text-[13px]">
            <span className="text-ink-2" title={s.hint}>
              {s.label}
            </span>
            <div className="relative h-5 bg-[repeating-linear-gradient(90deg,transparent_0,transparent_calc(10%-1px),var(--color-rule-soft)_calc(10%-1px),var(--color-rule-soft)_10%)]">
              <div
                className="absolute inset-y-0"
                style={{
                  left: x(start),
                  width: x(width),
                  background:
                    s.kind === "base"
                      ? color
                      : "repeating-linear-gradient(135deg,var(--color-nmcm) 0 3px,var(--color-nmcm-wash) 3px 6px)",
                  opacity: s.kind === "base" ? 0.9 : 1,
                }}
              />
            </div>
            <span className={`num ${s.kind === "pen" && s.value < 0 ? "text-nmcm" : ""}`}>
              {s.kind === "base" ? num(s.value, 0) : s.value === 0 ? "0" : num(s.value, 1)}
            </span>
          </div>
        );
      })}
      <div className="grid grid-cols-[112px_1fr_44px] items-center gap-3 border-t border-rule pt-2">
        <span className="font-medium">Score</span>
        <div className="relative h-6">
          <div className="absolute inset-y-0 left-0 bg-ink" style={{ width: x(b.score) }} />
          {compare ? (
            <div
              className="absolute -inset-y-1 w-0.5 bg-pmc"
              style={{ left: x(compare.score) }}
              title={`Current score ${num(compare.score, 1)}`}
            />
          ) : null}
        </div>
        <span className="num h-display text-[22px]">{num(b.score, 1)}</span>
      </div>
    </div>
  );
}
