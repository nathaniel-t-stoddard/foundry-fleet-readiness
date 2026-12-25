export const STATUSES = ["FMC", "PMC", "NMCM", "NMCS"] as const;
export type Status = (typeof STATUSES)[number];

export const STATUS_META: Record<
  Status,
  {
    label: string;
    short: string;
    color: string;
    /** Status as text on light surfaces. */
    text: string;
    /** Text placed on the status fill (bar segments). */
    onFill: string;
  }
> = {
  FMC: {
    label: "Fully mission capable",
    short: "Full",
    color: "var(--color-fmc)",
    text: "text-fmc",
    onFill: "text-white",
  },
  PMC: {
    label: "Partially mission capable",
    short: "Partial",
    color: "var(--color-pmc)",
    text: "text-pmc-ink",
    onFill: "text-pmc-on",
  },
  NMCM: {
    label: "Not mission capable, maintenance",
    short: "Maintenance",
    color: "var(--color-nmcm)",
    text: "text-nmcm",
    onFill: "text-white",
  },
  NMCS: {
    label: "Not mission capable, supply",
    short: "Supply",
    color: "var(--color-nmcs)",
    text: "text-nmcs",
    onFill: "text-white",
  },
};

export function isStatus(s: unknown): s is Status {
  return typeof s === "string" && (STATUSES as readonly string[]).includes(s);
}

export const WORK_ORDER_STATUS: Record<string, string> = {
  open: "Open",
  in_work: "In work",
  awaiting_parts: "Awaiting parts",
  parts_in_transit: "Parts in transit",
  closed: "Closed",
};

export const ASSET_TYPES: Record<string, string> = {
  "RW-60": "Utility rotary-wing aircraft",
  "MTV-5T": "Medium tactical vehicle",
  "LTV-4": "Light tactical vehicle",
  "GEN-60K": "60 kW generator",
  "MHE-10K": "Rough-terrain forklift",
};

export const DEPOT_IDS = ["CBG", "COS", "FAY", "KIL", "SAT", "TAC"] as const;
