import type { ReactNode } from "react";
import { ApiError } from "@/lib/api";

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 px-1 py-6 text-sm text-muted" role="status">
      <span className="inline-block size-3 animate-pulse rounded-full bg-rule" />
      {label}…
    </div>
  );
}

export function ErrorState({ error }: { error: unknown }) {
  const message =
    error instanceof ApiError
      ? error.status === 0 || error.status >= 500
        ? "The Ontology API is not responding. Check that the api service is running."
        : error.message
      : error instanceof TypeError
        ? "Cannot reach the Ontology API. Start the stack with `docker compose up` and reload."
        : error instanceof Error
          ? error.message
          : "Something went wrong.";
  return (
    <div className="rounded-[3px] border border-nmcm/40 bg-nmcm-wash px-3 py-2.5 text-sm text-nmcm" role="alert">
      {message}
    </div>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="px-1 py-6 text-sm text-muted">{children}</div>;
}
