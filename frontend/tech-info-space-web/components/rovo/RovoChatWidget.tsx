"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import {
  Activity,
  AlertCircle,
  Bot,
  Check,
  ChevronDown,
  ChevronRight,
  Copy,
  FileText,
  Loader2,
  MessageSquarePlus,
  MinusCircle,
  RefreshCw,
  Send,
  Square,
  X,
} from "lucide-react";
import { MarkdownViewer } from "@/components/page/MarkdownViewer";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAppDispatch, useAppSelector } from "@/store/hooks";
import type { RovoToolTrace } from "@/types/rovo";
import { startNewConversation } from "@/store/slices/rovoSlice";
import {
  confirmRovoActionThunk,
  fetchConversationsThunk,
  loadConversationThunk,
  sendRovoMessageThunk,
  stopRovoStreaming,
} from "@/store/thunks/rovoThunks";

const SUGGESTED_PROMPTS = [
  "Summarize this workspace's architecture",
  "Find pages discussing authentication or APIs",
  "Compare our core technical documents",
  "Find outdated or incomplete documentation",
];

const PIPELINE_STEP_LABELS: Record<string, string> = {
  hybrid_search: "Hybrid Search",
  semantic_search: "Semantic Search",
  search_pages: "Keyword Search",
  get_page: "Read Context Page",
  query_classification: "Query Classification",
  cache_lookup: "Cache Lookup",
  index_check: "RAG Index Check",
  query_embedding: "Query Embedding",
  dense_search: "Dense Vector Search",
  keyword_search: "Keyword FTS Search",
  rrf_fusion: "RRF Fusion",
  acl_revalidation: "ACL Permission Check",
  deduplication: "Chunk Deduplication",
  reranking: "Cross-Encoder Rerank",
  context_packing: "Context Packing",
  llm_generation: "LLM Generation",
  citation_validation: "Citation Validation",
};

function formatStepLabel(tool: string): string {
  if (PIPELINE_STEP_LABELS[tool]) return PIPELINE_STEP_LABELS[tool];
  return tool
    .split("_")
    .map((part) => (part ? part[0].toUpperCase() + part.slice(1) : ""))
    .join(" ");
}

function formatDurationMs(ms?: number): string | null {
  if (ms === undefined || ms === null) return null;
  if (ms < 1000) return `${ms}ms`;
  return `${(ms / 1000).toFixed(2)}s`;
}

function RagPipelineLog({
  steps,
  isStreaming,
  agentStatus,
}: {
  steps: RovoToolTrace[];
  isStreaming: boolean;
  agentStatus: string | null;
}) {
  const [expanded, setExpanded] = useState(isStreaming);

  useEffect(() => {
    if (isStreaming) {
      setExpanded(true);
    }
  }, [isStreaming]);

  if (steps.length === 0 && !(isStreaming && agentStatus)) {
    return null;
  }

  const maxElapsedMs = steps.reduce(
    (max, item) => (typeof item.elapsed_ms === "number" && item.elapsed_ms > max ? item.elapsed_ms : max),
    0,
  );
  const totalLabel = maxElapsedMs > 0 ? formatDurationMs(maxElapsedMs) : null;
  const hasError = steps.some((s) => s.status === "error" || s.status === "blocked");

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50/80 text-[11px] dark:border-slate-800 dark:bg-slate-900/70">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center justify-between gap-2 px-2.5 py-1.5 text-left font-medium text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-slate-100"
      >
        <span className="flex items-center gap-1.5 truncate">
          {expanded ? (
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
          )}
          <Activity
            className={`h-3.5 w-3.5 shrink-0 ${
              hasError ? "text-red-500" : isStreaming ? "animate-pulse text-blue-500" : "text-blue-500"
            }`}
          />
          <span>RAG Pipeline Log</span>
          <span className="text-[10px] font-normal text-slate-400">
            ({steps.length} {steps.length === 1 ? "step" : "steps"}
            {totalLabel ? ` · ${totalLabel}` : ""})
          </span>
        </span>
        {isStreaming && agentStatus && (
          <span className="truncate text-[10px] font-normal text-blue-600 dark:text-blue-400">
            {agentStatus}
          </span>
        )}
      </button>

      {expanded && (
        <div className="space-y-1 border-t border-slate-200 px-2.5 py-2 dark:border-slate-800">
          {steps.length === 0 && isStreaming && agentStatus && (
            <div className="flex items-center gap-1.5 text-slate-500 dark:text-slate-400">
              <Loader2 className="h-3 w-3 shrink-0 animate-spin text-blue-500" />
              <span>{agentStatus}</span>
            </div>
          )}
          {steps.map((step, idx) => {
            const dur = formatDurationMs(step.duration_ms);
            const elapsed = formatDurationMs(step.elapsed_ms);
            return (
              <div
                key={`${step.tool}-${idx}`}
                className="flex items-start justify-between gap-2 text-[11px] leading-snug"
              >
                <div className="flex min-w-0 items-start gap-1.5">
                  {step.status === "running" ? (
                    <Loader2 className="mt-0.5 h-3 w-3 shrink-0 animate-spin text-blue-500" />
                  ) : step.status === "error" || step.status === "blocked" ? (
                    <AlertCircle className="mt-0.5 h-3 w-3 shrink-0 text-red-500" />
                  ) : step.status === "skipped" ? (
                    <MinusCircle className="mt-0.5 h-3 w-3 shrink-0 text-slate-400" />
                  ) : (
                    <Check className="mt-0.5 h-3 w-3 shrink-0 text-emerald-500" />
                  )}
                  <div className="min-w-0">
                    <span className="font-medium text-slate-700 dark:text-slate-200">
                      {formatStepLabel(step.tool)}
                    </span>
                    {step.detail && (
                      <span className="ml-1.5 break-words text-slate-500 dark:text-slate-400">
                        {step.detail}
                      </span>
                    )}
                  </div>
                </div>
                {(dur || elapsed) && (
                  <span className="shrink-0 font-mono text-[10px] text-slate-400">
                    {dur ?? `+${elapsed}`}
                  </span>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export function RovoChatWidget({ compact = false }: { compact?: boolean }) {
  const dispatch = useAppDispatch();
  const activeWorkspaceId = useAppSelector((state) => state.workspace.activeWorkspaceId);
  const activePageId = useAppSelector((state) => state.page.activePage?.id ?? null);
  const {
    conversations,
    activeConversationId,
    messages,
    isStreaming,
    agentStatus,
    toolTrace,
    pendingActions,
  } = useAppSelector((state) => state.rovo);

  const [input, setInput] = useState("");
  const [copiedId, setCopiedId] = useState<string | null>(null);

  useEffect(() => {
    if (activeWorkspaceId) {
      void dispatch(fetchConversationsThunk(activeWorkspaceId));
    }
  }, [activeWorkspaceId, dispatch]);

  const sendPrompt = (text: string) => {
    if (!activeWorkspaceId || !text.trim() || isStreaming) return;
    void dispatch(
      sendRovoMessageThunk({
        workspaceId: activeWorkspaceId,
        message: text.trim(),
        conversationId: activeConversationId,
        contextPageId: activePageId,
      }),
    );
    setInput("");
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    sendPrompt(input);
  };

  const handleCopy = async (id: string, content: string) => {
    await navigator.clipboard.writeText(content);
    setCopiedId(id);
    window.setTimeout(() => setCopiedId(null), 1500);
  };

  const handleRegenerate = () => {
    const lastUser = [...messages].reverse().find((m) => m.role === "user");
    if (lastUser) {
      sendPrompt(lastUser.content);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col">
      {/* Header Controls */}
      <div className="flex shrink-0 items-center justify-between gap-2 border-b border-slate-200 pb-3 dark:border-slate-800">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Bot className="h-4 w-4 text-blue-600 dark:text-blue-400" />
          <span>Rovo AI</span>
          <Badge>gemma4:latest</Badge>
        </div>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="sm"
            title="New conversation"
            onClick={() => dispatch(startNewConversation())}
          >
            <MessageSquarePlus className="h-4 w-4" />
          </Button>
          {!compact && (
            <select
              className="max-w-44 rounded-md border border-slate-300 bg-white px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-950"
              value={activeConversationId ?? ""}
              onChange={(e) => {
                if (e.target.value) void dispatch(loadConversationThunk(e.target.value));
              }}
            >
              <option value="">History ({conversations.length})</option>
              {conversations.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.title}
                </option>
              ))}
            </select>
          )}
        </div>
      </div>

      {/* Messages */}
      <div className="flex-1 min-h-0 space-y-4 overflow-y-auto py-4">
        {messages.length === 0 && (
          <div className="space-y-3">
            <p className="text-xs text-slate-500 dark:text-slate-400">
              Ask Rovo anything across spaces you are authorized to read:
            </p>
            <div className="flex flex-wrap gap-1.5">
              {SUGGESTED_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={!activeWorkspaceId}
                  onClick={() => sendPrompt(prompt)}
                  className="rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-left text-xs text-slate-700 hover:bg-blue-50 hover:text-blue-700 disabled:opacity-50 dark:border-slate-800 dark:bg-slate-950 dark:text-slate-300 dark:hover:bg-blue-950/50"
                >
                  {prompt}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`rounded-xl p-3 text-xs ${
              msg.role === "user"
                ? "ml-6 bg-blue-600 text-white"
                : "border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-950"
            }`}
          >
            {msg.role === "user" ? (
              <p className="whitespace-pre-wrap">{msg.content}</p>
            ) : (
              <div className="space-y-2.5">
                <RagPipelineLog
                  steps={msg.status === "streaming" ? toolTrace : msg.agent_trace}
                  isStreaming={msg.status === "streaming" && isStreaming}
                  agentStatus={msg.status === "streaming" ? agentStatus : null}
                />

                {msg.content ? (
                  <MarkdownViewer content={msg.content} />
                ) : (
                  <span className="animate-pulse text-slate-400">Thinking...</span>
                )}

                {msg.citations.length > 0 && (
                  <div className="border-t border-slate-200 pt-2 dark:border-slate-800">
                    <div className="mb-1 text-[11px] font-semibold text-slate-500">Sources</div>
                    <div className="flex flex-wrap gap-1.5">
                      {msg.citations.map((cite) => (
                        <Link
                          key={`${msg.id}-${cite.page_id}`}
                          href={cite.url || `/pages/${cite.page_id}`}
                          className="inline-flex items-center gap-1 rounded-md border border-blue-200 bg-blue-50 px-2 py-0.5 text-[11px] font-medium text-blue-700 hover:underline dark:border-blue-900 dark:bg-blue-950/50 dark:text-blue-300"
                        >
                          <FileText className="h-3 w-3" />
                          <span>{cite.page_title}</span>
                          <span>v{cite.page_version}</span>
                        </Link>
                      ))}
                    </div>
                  </div>
                )}

                {msg.status !== "streaming" && msg.content && (
                  <div className="flex items-center gap-2 pt-1 text-[11px] text-slate-400">
                    <button
                      type="button"
                      onClick={() => void handleCopy(msg.id, msg.content)}
                      className="inline-flex items-center gap-1 hover:text-slate-700 dark:hover:text-slate-200"
                    >
                      {copiedId === msg.id ? (
                        <Check className="h-3 w-3 text-emerald-500" />
                      ) : (
                        <Copy className="h-3 w-3" />
                      )}
                      {copiedId === msg.id ? "Copied" : "Copy"}
                    </button>
                    <button
                      type="button"
                      onClick={handleRegenerate}
                      className="inline-flex items-center gap-1 hover:text-slate-700 dark:hover:text-slate-200"
                    >
                      <RefreshCw className="h-3 w-3" /> Regenerate
                    </button>
                  </div>
                )}
              </div>
            )}
          </div>
        ))}

        {/* Human-in-the-loop Pending Write/Delete Confirmations */}
        {pendingActions.map((act) => (
          <div
            key={act.confirmation_id}
            className="space-y-2 rounded-lg border border-amber-300 bg-amber-50 p-3 text-xs dark:border-amber-800 dark:bg-amber-950/40"
          >
            <div className="font-semibold text-amber-900 dark:text-amber-200">
              Confirm {act.action}: {act.title ?? act.page_id}
            </div>
            {act.diff && (
              <pre className="max-h-32 overflow-auto rounded bg-white p-2 font-mono text-[10px] dark:bg-slate-950">
                {act.diff}
              </pre>
            )}
            <div className="flex gap-2">
              <Button
                size="sm"
                onClick={() =>
                  void dispatch(
                    confirmRovoActionThunk({
                      confirmationId: act.confirmation_id,
                      approved: true,
                    }),
                  )
                }
              >
                <Check className="h-3.5 w-3.5" /> Approve
              </Button>
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  void dispatch(
                    confirmRovoActionThunk({
                      confirmationId: act.confirmation_id,
                      approved: false,
                    }),
                  )
                }
              >
                <X className="h-3.5 w-3.5" /> Reject
              </Button>
            </div>
          </div>
        ))}
      </div>

      {/* Input Composer */}
      <form
        onSubmit={handleSubmit}
        className="flex shrink-0 items-center gap-2 border-t border-slate-200 pt-3 dark:border-slate-800"
      >
        <Input
          placeholder={
            activeWorkspaceId ? "Ask Rovo AI..." : "Select or create a workspace first"
          }
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={!activeWorkspaceId || isStreaming}
        />
        {isStreaming ? (
          <Button type="button" variant="danger" size="sm" onClick={stopRovoStreaming}>
            <Square className="h-3.5 w-3.5" /> Stop
          </Button>
        ) : (
          <Button type="submit" size="sm" disabled={!activeWorkspaceId || !input.trim()}>
            <Send className="h-3.5 w-3.5" />
          </Button>
        )}
      </form>
    </div>
  );
}
