import clsx from "clsx";
import { STATUS_META, STATUSES, type Status } from "@/lib/status";

/** Segmented readiness bar: FMC | PMC | NMCM | NMCS proportional to counts. */
export function StatusBar({
  counts,
  height = 10,
  showLabels = false,
  className,
}: {
  counts: Partial<Record<Status, number>>;
  height?: number;
  showLabels?: boolean;
  className?: string;
}) {
  const total = STATUSES.reduce((s, k) => s + (counts[k] ?? 0), 0);
  const summary = STATUSES.map((s) => `${s} ${counts[s] ?? 0}`).join(", ");
  return (
    <div
      className={clsx("flex w-full gap-px overflow-hidden rounded-[2px] bg-rule-soft", className)}
      style={{ height }}
      role="img"
      aria-label={summary}
    >
      {total === 0
        ? null
        : STATUSES.map((s) =>
            (counts[s] ?? 0) > 0 ? (
              <div
                key={s}
                className={clsx(
                  "strip-seg flex items-center overflow-hidden px-1.5 text-[12px] font-semibold",
                  STATUS_META[s].onFill,
                )}
                style={{ flexGrow: counts[s] ?? 0, flexBasis: 0, background: STATUS_META[s].color }}
                title={`${STATUS_META[s].label}: ${counts[s]}`}
              >
                {showLabels ? <span className="truncate">{counts[s]}</span> : null}
              </div>
            ) : null,
          )}
    </div>
  );
}
