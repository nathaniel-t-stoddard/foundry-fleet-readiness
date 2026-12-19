"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { ChevronRight, CornerDownLeft } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useUi } from "@/components/shell/ui-context";
import { Button } from "@/components/ui/Button";
import { Sheet } from "@/components/ui/Sheet";
import { ErrorState } from "@/components/ui/States";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOntologyMeta } from "@/lib/ontology/hooks";
import type { ValidationResult } from "@/lib/ontology/types";
import { Markdownish } from "./Markdownish";

interface TraceStep {
  step: number;
  tool: string;
  input: Record<string, unknown>;
  ok: boolean;
  error?: string;
  ms: number;
}
interface Proposal {
  actionType: string;
  parameters: Record<string, unknown>;
  rationale: string;
  validation: ValidationResult;
}
interface ChatResponse {
  answer: string;
  proposals: Proposal[];
  trace: TraceStep[];
  usage: Record<string, number>;
  mode: string;
  model: string | null;
  replayMiss: boolean;
}
interface Turn {
  role: "user" | "assistant";
  content: string;
  response?: ChatResponse;
}
interface Suggestions {
  mode: string;
  questions: { id: string; question: string; category: string; recorded: boolean }[];
}

const TOOL_LABEL: Record<string, string> = {
  search_objects: "Searched",
  aggregate_objects: "Aggregated",
  get_object: "Opened",
  get_linked_objects: "Followed link",
  run_function: "Ran function",
  propose_action: "Proposed action",
};

function describe(step: TraceStep): string {
  const i = step.input as Record<string, string | string[]>;
  switch (step.tool) {
    case "search_objects":
    case "aggregate_objects": {
      const where = i.where_json && i.where_json !== "{}" ? ` where ${i.where_json}` : "";
      const by = Array.isArray(i.group_by) && i.group_by.length ? ` by ${i.group_by.join(", ")}` : "";
      return `${i.object_type}${by}${where}`;
    }
    case "get_object":
      return `${i.object_type} ${i.primary_key}`;
    case "get_linked_objects":
      return `${i.object_type} ${i.primary_key} → ${i.link_name}`;
    case "run_function":
      return `${i.function_name}(${i.args_json && i.args_json !== "{}" ? i.args_json : ""})`;
    case "propose_action":
      return String(i.action_type);
    default:
      return "";
  }
}

function Trace({ trace }: { trace: TraceStep[] }) {
  const [open, setOpen] = useState(false);
  if (!trace.length) return null;
  return (
    <div className="mt-2 text-[12.5px]">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1 text-muted hover:text-ink"
        aria-expanded={open}
      >
        <ChevronRight
          size={14}
          className={open ? "rotate-90 transition-transform" : "transition-transform"}
          aria-hidden
        />
        {trace.length} Ontology {trace.length === 1 ? "lookup" : "lookups"}
      </button>
      {open ? (
        <ol className="mt-1 space-y-1 border-l border-rule pl-3">
          {trace.map((t, i) => (
            <li key={i} className={t.ok ? "text-ink-2" : "text-nmcm"}>
              <span className="font-medium">{TOOL_LABEL[t.tool] ?? t.tool}</span> {describe(t)}
              {t.ok ? null : <span className="block text-[12px]">{t.error}</span>}
            </li>
          ))}
        </ol>
      ) : null}
    </div>
  );
}

function ProposalCard({ p }: { p: Proposal }) {
  const { openAction } = useUi();
  const meta = useOntologyMeta().data?.actionTypes.find((a) => a.apiName === p.actionType);
  const valid = p.validation.result === "VALID";
  return (
    <div className="mt-3 rounded-[3px] border border-rule bg-white p-3 text-[13px]">
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-medium">{meta?.displayName ?? p.actionType}</span>
        <span className={valid ? "text-fmc" : "text-nmcm"}>{valid ? "Passes checks" : "Would be rejected"}</span>
      </div>
      <dl className="mt-1.5 grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-ink-2">
        {Object.entries(p.parameters).map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-muted">{k}</dt>
            <dd>{String(v)}</dd>
          </div>
        ))}
      </dl>
      {!valid ? (
        <p className="mt-1.5 text-nmcm">
          {p.validation.submissionCriteria
            .filter((c) => c.result === "INVALID")
            .map((c) => c.message)
            .join(" ")}
        </p>
      ) : null}
      <Button
        size="sm"
        variant={valid ? "primary" : "secondary"}
        className="mt-2.5"
        onClick={() =>
          openAction({
            action: p.actionType,
            prefill: p.parameters,
            origin: "copilot-proposal",
            rationale: p.rationale,
          })
        }
      >
        Review and apply
      </Button>
    </div>
  );
}

export function CopilotDrawer() {
  const { copilotOpen, closeCopilot, copilotSeed } = useUi();
  const { ready, user } = useAuth();
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const suggestions = useQuery<Suggestions>({
    queryKey: ["copilot-suggestions"],
    queryFn: () => api("/api/copilot/suggestions"),
    enabled: ready && copilotOpen,
  });
  const chat = useMutation<ChatResponse, Error, Turn[]>({
    mutationFn: (history) =>
      api("/api/copilot/chat", { body: { messages: history.map(({ role, content }) => ({ role, content })) } }),
    onSuccess: (res) => setTurns((t) => [...t, { role: "assistant", content: res.answer, response: res }]),
  });

  const send = (text: string) => {
    const q = text.trim();
    if (!q || chat.isPending) return;
    const next = [...turns, { role: "user" as const, content: q }];
    setTurns(next);
    setDraft("");
    chat.mutate(next.slice(-12));
  };

  useEffect(() => {
    if (copilotOpen && copilotSeed) setDraft(copilotSeed);
  }, [copilotOpen, copilotSeed]);
  // biome-ignore lint/correctness/useExhaustiveDependencies: scroll whenever a turn is added or a reply starts
  useEffect(() => {
    bottom.current?.scrollIntoView({ block: "end" });
  }, [turns.length, chat.isPending]);

  const mode = suggestions.data?.mode;
  return (
    <Sheet
      open={copilotOpen}
      onOpenChange={(o) => !o && closeCopilot()}
      title="Readiness copilot"
      description={`Answers from the Ontology with ${user?.title.toLowerCase() ?? "your"} permissions. It can propose actions; you decide whether to apply them.`}
      width={540}
    >
      <div className="flex h-full flex-col">
        <div className="flex-1 space-y-5 px-5 py-4 text-[14.5px]">
          {mode === "replay" ? (
            <p className="rounded-[3px] bg-rule-soft px-3 py-2 text-[13px] text-ink-2">
              This demo replays recorded model responses, so it costs nothing to run. Suggested questions have
              recordings; run the stack locally with LLM_MODE=live to ask anything.
            </p>
          ) : null}
          {turns.length === 0 ? (
            <div>
              <h3 className="mb-2 text-[13px] font-medium text-muted">Try asking</h3>
              <ul className="space-y-1.5">
                {(suggestions.data?.questions ?? []).map((q) => (
                  <li key={q.id}>
                    <button
                      type="button"
                      onClick={() => send(q.question)}
                      className="w-full rounded-[3px] border border-rule bg-white px-3 py-2 text-left text-[14px] hover:border-ink-2"
                    >
                      {q.question}
                      {mode === "replay" && !q.recorded ? (
                        <span className="ml-2 text-[12px] text-muted">not recorded</span>
                      ) : null}
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {turns.map((t, i) =>
            t.role === "user" ? (
              <div key={i} className="ml-10 rounded-[3px] bg-ink px-3 py-2 text-panel">
                {t.content}
              </div>
            ) : (
              <div key={i}>
                <div className={t.response?.replayMiss ? "text-muted" : ""}>
                  <Markdownish text={t.content || "No answer."} />
                </div>
                {t.response ? <Trace trace={t.response.trace} /> : null}
                {t.response?.proposals.map((p, j) => (
                  <ProposalCard key={j} p={p} />
                ))}
              </div>
            ),
          )}
          {chat.isPending ? <p className="text-[13px] text-muted">Working through the Ontology…</p> : null}
          {chat.error ? <ErrorState error={chat.error} /> : null}
          <div ref={bottom} />
        </div>
        <form
          className="sticky bottom-0 flex gap-2 border-t border-rule bg-panel px-5 py-3"
          onSubmit={(e) => {
            e.preventDefault();
            send(draft);
          }}
        >
          <label htmlFor="copilot-input" className="sr-only">
            Ask the copilot
          </label>
          <textarea
            id="copilot-input"
            rows={2}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                send(draft);
              }
            }}
            placeholder="Ask about readiness, work orders, parts or missions"
            className="min-h-[44px] flex-1 resize-none rounded-[3px] border border-rule bg-white px-3 py-2 text-sm"
          />
          <Button
            type="submit"
            variant="primary"
            className="h-auto self-stretch"
            disabled={!draft.trim() || chat.isPending}
            aria-label="Send"
          >
            <CornerDownLeft size={16} aria-hidden />
          </Button>
        </form>
      </div>
    </Sheet>
  );
}
