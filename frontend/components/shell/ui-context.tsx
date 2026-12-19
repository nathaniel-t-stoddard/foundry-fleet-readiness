"use client";

import { createContext, type ReactNode, useCallback, useContext, useMemo, useState } from "react";
import type { ActionOrigin } from "@/lib/ontology/types";

export interface ActionRequest {
  action: string;
  prefill?: Record<string, unknown>;
  origin?: ActionOrigin;
  rationale?: string;
}

interface UiState {
  copilotOpen: boolean;
  copilotSeed: string | null;
  openCopilot: (question?: string) => void;
  closeCopilot: () => void;
  actionRequest: ActionRequest | null;
  openAction: (req: ActionRequest) => void;
  closeAction: () => void;
}

const UiContext = createContext<UiState | null>(null);

export function UiProvider({ children }: { children: ReactNode }) {
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [copilotSeed, setCopilotSeed] = useState<string | null>(null);
  const [actionRequest, setActionRequest] = useState<ActionRequest | null>(null);
  const openCopilot = useCallback((question?: string) => {
    setCopilotSeed(question ?? null);
    setCopilotOpen(true);
  }, []);
  const value = useMemo<UiState>(
    () => ({
      copilotOpen,
      copilotSeed,
      openCopilot,
      closeCopilot: () => setCopilotOpen(false),
      actionRequest,
      openAction: setActionRequest,
      closeAction: () => setActionRequest(null),
    }),
    [copilotOpen, copilotSeed, openCopilot, actionRequest],
  );
  return <UiContext.Provider value={value}>{children}</UiContext.Provider>;
}

export function useUi(): UiState {
  const ctx = useContext(UiContext);
  if (!ctx) throw new Error("useUi must be used inside UiProvider");
  return ctx;
}
