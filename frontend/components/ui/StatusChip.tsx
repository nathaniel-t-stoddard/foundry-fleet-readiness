import clsx from "clsx";
import { isStatus, STATUS_META } from "@/lib/status";

const WASH: Record<string, string> = {
  FMC: "bg-fmc-wash text-fmc",
  PMC: "bg-pmc-wash text-pmc-ink",
  NMCM: "bg-nmcm-wash text-nmcm",
  NMCS: "bg-nmcs-wash text-nmcs",
};

export function StatusChip({ status, size = "md" }: { status: string | null | undefined; size?: "sm" | "md" | "lg" }) {
  if (!isStatus(status)) return <span className="text-muted">–</span>;
  return (
    <span
      title={STATUS_META[status].label}
      className={clsx(
        "inline-flex items-center gap-1.5 rounded-[2px] font-display font-semibold tracking-wide",
        WASH[status],
        size === "sm" && "px-1.5 py-px text-[12px]",
        size === "md" && "px-2 py-0.5 text-[13px]",
        size === "lg" && "px-2.5 py-1 text-lg",
      )}
    >
      <span aria-hidden className="size-2 rounded-full" style={{ background: STATUS_META[status].color }} />
      {status}
    </span>
  );
}
