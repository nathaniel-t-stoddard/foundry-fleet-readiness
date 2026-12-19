"use client";

import { MessageSquareText } from "lucide-react";
import type { ReactNode } from "react";
import { ActionDialog } from "@/components/actions/ActionDialog";
import { CopilotDrawer } from "@/components/copilot/CopilotDrawer";
import { Button } from "@/components/ui/Button";
import { NavRail } from "./NavRail";
import { PersonaSwitcher } from "./PersonaSwitcher";
import { ReadinessStrip } from "./ReadinessStrip";
import { UiProvider, useUi } from "./ui-context";

function TopBar() {
  const { openCopilot } = useUi();
  return (
    <header className="flex min-h-[76px] shrink-0 items-center gap-6 border-b border-rule bg-panel px-6 py-2.5">
      <ReadinessStrip />
      <div className="flex shrink-0 items-end gap-3">
        <PersonaSwitcher />
        <Button variant="primary" onClick={() => openCopilot()} className="h-8">
          <MessageSquareText size={16} aria-hidden />
          Copilot
        </Button>
      </div>
    </header>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <UiProvider>
      <div className="flex h-dvh overflow-hidden">
        <NavRail />
        <div className="flex min-w-0 flex-1 flex-col">
          <TopBar />
          <main className="min-h-0 flex-1 overflow-y-auto px-6 py-5">{children}</main>
        </div>
      </div>
      <CopilotDrawer />
      <ActionDialog />
    </UiProvider>
  );
}
