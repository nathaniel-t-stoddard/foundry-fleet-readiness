export const STATUSES = ["FMC", "PMC", "NMCM", "NMCS"] as const;
export type Status = (typeof STATUSES)[number];

export const STATUS_META: Record<Status, { label: string; short: string; color: string; text: string }> = {
  FMC: { label: "Fully mission capable", short: "Full", color: "var(--color-fmc)", text: "text-fmc" },
  PMC: { label: "Partially mission capable", short: "Partial", color: "var(--color-pmc)", text: "text-pmc-ink" },
  NMCM: {
    label: "Not mission capable, maintenance",
    short: "Maintenance",
    color: "var(--color-nmcm)",
    text: "text-nmcm",
  },
  NMCS: { label: "Not mission capable, supply", short: "Supply", color: "var(--color-nmcs)", text: "text-nmcs" },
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
