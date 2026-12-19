"use client";

import { type Persona, useAuth } from "@/lib/auth";

const OPTIONS: { value: Persona; label: string }[] = [
  { value: "analyst", label: "Readiness analyst (read only)" },
  { value: "planner", label: "Maintenance planner" },
  { value: "commander", label: "Commander" },
  { value: "admin", label: "Administrator" },
];

export function PersonaSwitcher() {
  const { persona, setPersona, user, error } = useAuth();
  return (
    <label className="flex flex-col text-[12px] text-muted">
      <span>Signed in as {user ? <span className="text-ink">{user.display_name}</span> : "…"}</span>
      <select
        value={persona}
        onChange={(e) => setPersona(e.target.value as Persona)}
        className="mt-0.5 h-8 rounded-[3px] border border-rule bg-panel px-2 text-[13.5px] text-ink"
        aria-label="Demo persona"
      >
        {OPTIONS.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      {error ? <span className="mt-0.5 text-nmcm">API unreachable</span> : null}
    </label>
  );
}
