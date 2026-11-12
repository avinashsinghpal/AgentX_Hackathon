"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import {
  Bot,
  User,
  ArrowLeft,
  Send,
  ChevronDown,
  ChevronUp,
  CheckCircle2,
  Clock,
  XCircle,
} from "lucide-react";
import { toast } from "sonner";
import { Spinner } from "@/components/ui/spinner";
import { apiFetch } from "@/lib/api-client";
import { formatINR } from "@/lib/format";

interface ToolCallStep {
  tool_name: string;
  label?: string;
  tool_args?: Record<string, unknown>;
  outcome: string;
  duration_ms?: number;
  timestamp?: string;
}

interface CaseDetail {
  case: {
    id: string;
    case_number: string;
    order_number: string;
    seller_name: string;
    issue_category: string;
    status: string;
    decision?: string | null;
    created_at: string;
  };
  order: {
    id: string;
    order_number: string;
    seller_name: string;
    total_amount: number;
    currency: string;
    order_status: string;
    payment_method: string;
    tracking_number?: string | null;
    carrier?: string | null;
    delivery_date?: string | null;
  };
  customer_narrative: string;
  evidence_urls: string[];
  messages: Array<{
    id: string;
    sender_role: string;
    message: string;
    tool_calls?: ToolCallStep[] | null;
    decision_badge?: string | null;
    source?: string | null;
    created_at: string;
  }>;
}

interface StreamingState {
  active: boolean;
  typing: boolean;
  steps: ToolCallStep[];
  badge: string | null;
  text: string;
}

async function consumeSseResponse(
  response: Response,
  onEvent: (eventName: string, payload: Record<string, unknown>) => void
) {
  if (!response.body) return;
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const processBlock = (rawBlock: string) => {
    const block = rawBlock.trim();
    if (!block) return;
    let eventName = "message";
    const dataLines: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith("event:")) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith("data:")) {
        dataLines.push(line.slice(5).trim());
      }
    }
    if (dataLines.length === 0) return;
    try {
      const parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
      onEvent(eventName, parsed);
    } catch {
      // Ignore malformed chunk
    }
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split(/\r?\n\r?\n/);
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      processBlock(part);
    }
  }
  if (buffer.trim()) {
    processBlock(buffer);
  }
}

export default function CaseRoomPage() {
  const params = useParams();
  const router = useRouter();
  const caseId = params?.id as string;

  const [detail, setDetail] = useState<CaseDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [inputMsg, setInputMsg] = useState("");
  const [sending, setSending] = useState(false);
  const [reducedMotion, setReducedMotion] = useState(false);
  const [expandedInvestigations, setExpandedInvestigations] = useState<Record<string, boolean>>({});
  const [streaming, setStreaming] = useState<StreamingState>({
    active: false,
    typing: false,
    steps: [],
    badge: null,
    text: "",
  });

  const messagesEndRef = useRef<HTMLDivElement>(null);
  const initialStreamTriggeredRef = useRef(false);

  useEffect(() => {
    if (typeof window === "undefined" || !window.matchMedia) return;
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReducedMotion(mq.matches);
    update();
    mq.addEventListener?.("change", update);
    return () => mq.removeEventListener?.("change", update);
  }, []);

  const fetchCaseDetail = useCallback(async () => {
    if (!caseId) return;
    try {
      const res = await fetch(`/api/v1/buyer/cases/${caseId}`);
      if (res.ok) {
        const data = (await res.json()) as CaseDetail;
        setDetail(data);
        const latestAgent = [...(data.messages || [])]
          .reverse()
          .find((m) => m.sender_role === "agent" && m.tool_calls && m.tool_calls.length > 0);
        if (latestAgent) {
          setExpandedInvestigations((prev) => ({
            ...prev,
            [latestAgent.id]: prev[latestAgent.id] ?? true,
          }));
        }
      } else {
        toast.error("Failed to load resolution room");
      }
    } catch {
      toast.error("Network error while connecting to resolution room");
    } finally {
      setLoading(false);
    }
  }, [caseId]);

  const handleStreamEvent = useCallback(
    (eventName: string, payload: Record<string, unknown>) => {
      if (eventName === "typing") {
        setStreaming((prev) => ({ ...prev, active: true, typing: true }));
      } else if (eventName === "investigation_step") {
        const step = payload as unknown as ToolCallStep;
        setStreaming((prev) => ({
          ...prev,
          active: true,
          typing: false,
          steps: [...prev.steps, step],
        }));
      } else if (eventName === "decision_badge") {
        const badge = typeof payload.badge === "string" ? payload.badge : null;
        setStreaming((prev) => ({ ...prev, badge }));
      } else if (eventName === "agent_token") {
        const token = typeof payload.token === "string" ? payload.token : "";
        setStreaming((prev) => ({
          ...prev,
          active: true,
          typing: false,
          text: prev.text + token,
        }));
      }
    },
    []
  );

  const runInitialStream = useCallback(async () => {
    if (!caseId) return;
    setSending(true);
    setStreaming({
      active: true,
      typing: true,
      steps: [],
      badge: null,
      text: "",
    });
    try {
      const res = await fetch(`/api/v1/buyer/cases/${caseId}/chat/stream`);
      if (res.ok) {
        await consumeSseResponse(res, handleStreamEvent);
        await fetchCaseDetail();
      } else {
        toast.error("Failed to stream initial investigation");
      }
    } catch {
      toast.error("Network error streaming investigation");
    } finally {
      setStreaming({ active: false, typing: false, steps: [], badge: null, text: "" });
      setSending(false);
      router.replace(`/buyer/cases/${caseId}`);
    }
  }, [caseId, fetchCaseDetail, handleStreamEvent, router]);

  useEffect(() => {
    void fetchCaseDetail();
  }, [fetchCaseDetail]);

  useEffect(() => {
    if (!detail || initialStreamTriggeredRef.current) return;
    const wantsStream =
      typeof window !== "undefined" &&
      new URLSearchParams(window.location.search).get("stream") === "1";
    const hasAgentMsg = detail.messages.some((m) => m.sender_role === "agent");
    if (wantsStream && !hasAgentMsg) {
      initialStreamTriggeredRef.current = true;
      void runInitialStream();
    }
  }, [detail, runInitialStream]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: reducedMotion ? "auto" : "smooth",
    });
  }, [detail?.messages, streaming.steps.length, streaming.text, reducedMotion]);

  const toggleInvestigation = (msgId: string) => {
    setExpandedInvestigations((prev) => ({
      ...prev,
      [msgId]: !prev[msgId],
    }));
  };

  const handleSendMessage = async (e: React.FormEvent) => {
    e.preventDefault();
    const text = inputMsg.trim();
    if (!text || sending) return;

    const tempCustomerMsg = {
      id: `temp-${Date.now()}`,
      sender_role: "buyer",
      message: text,
      created_at: new Date().toISOString(),
    };

    if (detail) {
      setDetail({
        ...detail,
        messages: [...detail.messages, tempCustomerMsg],
      });
    }

    setInputMsg("");
    setSending(true);
    setStreaming({
      active: true,
      typing: true,
      steps: [],
      badge: null,
      text: "",
    });

    try {
      const res = await apiFetch(`/api/v1/buyer/cases/${caseId}/chat/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: text }),
      });

      if (res.ok) {
        await consumeSseResponse(res, handleStreamEvent);
        await fetchCaseDetail();
      } else {
        const err = await res.json().catch(() => ({}));
        toast.error(err.error?.message || "Failed to deliver message to agent");
      }
    } catch {
      toast.error("Network error delivering message");
    } finally {
      setStreaming({ active: false, typing: false, steps: [], badge: null, text: "" });
      setSending(false);
    }
  };

  if (loading) {
    return (
      <div className="py-24 text-center space-y-4">
        <div
          className={`w-8 h-8 border-2 border-foreground border-t-transparent rounded-full mx-auto ${
            reducedMotion ? "" : "animate-spin"
          }`}
        />
        <p className="text-xs font-mono text-muted-foreground uppercase tracking-wider">
          {reducedMotion ? "Working" : "Connecting to Autonomous Resolution Room..."}
        </p>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="py-24 text-center space-y-4">
        <p className="text-sm font-mono text-muted-foreground">Case not found or access denied.</p>
        <Link
          href="/buyer/cases"
          className="inline-flex h-9 px-5 rounded-full border border-border text-xs font-mono text-foreground hover:bg-foreground/[0.04] items-center"
        >
          Back to Cases
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6 max-w-4xl mx-auto flex flex-col h-[calc(100vh-8rem)]">
      {/* Room Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-border pb-4 shrink-0">
        <div className="flex items-center gap-3">
          <Link
            href="/buyer/cases"
            className="w-8 h-8 rounded-full border border-border flex items-center justify-center text-muted-foreground hover:text-foreground transition-colors"
            aria-label="Back to Cases"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-display text-2xl tracking-tight text-foreground">
                {detail.case.seller_name} Resolution Agent
              </span>
              <span className="text-[10px] font-mono px-2 py-0.5 rounded border border-border bg-foreground/[0.03]">
                {detail.case.case_number}
              </span>
            </div>
            <span className="text-xs font-mono text-muted-foreground">
              Order: {detail.order.order_number} &bull; Category: {detail.case.issue_category}
            </span>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {detail.case.status === "resolved" ? (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono border border-emerald-500/30 bg-emerald-500/10 text-emerald-400">
              <CheckCircle2 className="w-3.5 h-3.5" />
              <span>Resolved</span>
            </span>
          ) : detail.case.status === "rejected" ? (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono border border-destructive/30 bg-destructive/10 text-destructive">
              <XCircle className="w-3.5 h-3.5" />
              <span>Not Eligible</span>
            </span>
          ) : detail.case.status === "pending_approval" ? (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono border border-amber-500/30 bg-amber-500/10 text-amber-400">
              <Clock className="w-3.5 h-3.5" />
              <span>Needs Approval</span>
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-mono border border-blue-500/30 bg-blue-500/10 text-blue-400">
              <span
                className={`w-1.5 h-1.5 rounded-full bg-blue-400 ${
                  reducedMotion ? "" : "animate-pulse"
                }`}
              />
              <span>Investigating</span>
            </span>
          )}
        </div>
      </div>

      {/* Order Context Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 p-3 rounded-md border border-border bg-card/40 backdrop-blur text-xs font-mono shrink-0">
        <div>
          <span className="text-muted-foreground block text-[10px] uppercase">Amount</span>
          <span className="text-foreground font-medium">
            {formatINR(detail.order.total_amount, detail.order.currency)}
          </span>
        </div>
        <div>
          <span className="text-muted-foreground block text-[10px] uppercase">Courier Partner</span>
          <span className="text-foreground">{detail.order.carrier || "MetroCargo Express"}</span>
        </div>
        <div>
          <span className="text-muted-foreground block text-[10px] uppercase">Tracking AWB</span>
          <span className="text-foreground truncate block">
            {detail.order.tracking_number || "Not assigned"}
          </span>
        </div>
        <div>
          <span className="text-muted-foreground block text-[10px] uppercase">Delivery Date</span>
          <span className="text-foreground">
            {detail.order.delivery_date
              ? new Date(detail.order.delivery_date).toLocaleDateString("en-IN")
              : "In Transit"}
          </span>
        </div>
      </div>

      {/* Message Timeline */}
      <div className="flex-1 overflow-y-auto space-y-4 pr-2">
        {detail.messages.map((msg) => {
          const isBuyer = msg.sender_role === "buyer";
          const isExpanded = expandedInvestigations[msg.id];

          return (
            <div
              key={msg.id}
              className={`flex gap-3 text-xs font-mono ${
                isBuyer ? "justify-end" : "justify-start"
              }`}
            >
              {!isBuyer && (
                <div className="w-8 h-8 rounded-full border border-border bg-foreground/[0.04] flex items-center justify-center shrink-0">
                  <Bot className="w-4 h-4 text-emerald-400" />
                </div>
              )}

              <div
                className={`max-w-xl rounded-lg p-4 space-y-3 ${
                  isBuyer
                    ? "bg-secondary text-secondary-foreground"
                    : "bg-card border border-border text-foreground"
                }`}
              >
                <div className="flex items-center justify-between gap-3 text-[10px] text-muted-foreground border-b border-border/40 pb-2">
                  <span className="font-bold uppercase">
                    {isBuyer ? "You (Buyer)" : "SellerResolve Autonomous Agent"}
                  </span>
                  <span>
                    {new Date(msg.created_at).toLocaleTimeString([], {
                      hour: "2-digit",
                      minute: "2-digit",
                    })}
                  </span>
                </div>

                <p className="leading-relaxed whitespace-pre-wrap">{msg.message}</p>

                {/* Decision Badge */}
                {msg.decision_badge && (
                  <div className="pt-1">
                    <span
                      className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[10px] border font-bold ${
                        msg.decision_badge === "executed"
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                          : msg.decision_badge === "needs_approval"
                          ? "border-amber-500/40 bg-amber-500/10 text-amber-300"
                          : msg.decision_badge === "investigating"
                          ? "border-blue-500/40 bg-blue-500/10 text-blue-300"
                          : "border-destructive/40 bg-destructive/10 text-destructive"
                      }`}
                    >
                      <span>Decision: {msg.decision_badge.replace(/_/g, " ").toUpperCase()}</span>
                    </span>
                  </div>
                )}

                {/* Collapsible Investigation Drawer */}
                {msg.tool_calls && msg.tool_calls.length > 0 && (
                  <div className="pt-2 border-t border-border/50">
                    <button
                      type="button"
                      onClick={() => toggleInvestigation(msg.id)}
                      className="w-full flex items-center justify-between text-[11px] text-muted-foreground hover:text-foreground transition-colors"
                    >
                      <span>
                        Investigation ({msg.tool_calls.length} verified check
                        {msg.tool_calls.length > 1 ? "s" : ""})
                      </span>
                      {isExpanded ? (
                        <ChevronUp className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5" />
                      )}
                    </button>

                    {isExpanded && (
                      <div className="mt-2 space-y-2 pt-1">
                        {msg.tool_calls.map((tc, idx) => (
                          <div
                            key={idx}
                            className="p-2.5 rounded bg-background border border-border text-[10px] font-mono space-y-1"
                          >
                            <div className="flex items-center justify-between text-emerald-400">
                              <span className="font-bold flex items-center gap-1.5">
                                <CheckCircle2 className="w-3 h-3 shrink-0" />
                                <span>{tc.label || tc.tool_name}</span>
                              </span>
                              <span className="text-muted-foreground">
                                {typeof tc.duration_ms === "number"
                                  ? `${tc.duration_ms} ms`
                                  : tc.timestamp?.slice(11, 19)}
                              </span>
                            </div>
                            <div className="text-muted-foreground">
                              Outcome: <span className="text-foreground">{tc.outcome}</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {isBuyer && (
                <div className="w-8 h-8 rounded-full border border-border bg-foreground/[0.04] flex items-center justify-center shrink-0">
                  <User className="w-4 h-4 text-foreground" />
                </div>
              )}
            </div>
          );
        })}

        {/* Live Investigation + Typing + Streaming Agent Bubble */}
        {streaming.active && (
          <div className="flex gap-3 text-xs font-mono justify-start" data-testid="streaming-agent-turn">
            <div className="w-8 h-8 rounded-full border border-border bg-foreground/[0.04] flex items-center justify-center shrink-0">
              <Bot className="w-4 h-4 text-emerald-400" />
            </div>

            <div className="max-w-xl w-full rounded-lg p-4 space-y-3 bg-card border border-border text-foreground">
              <div className="flex items-center justify-between gap-3 text-[10px] text-muted-foreground border-b border-border/40 pb-2">
                <span className="font-bold uppercase">SellerResolve Autonomous Agent</span>
                {reducedMotion ? (
                  <span data-testid="reduced-motion-working">Working</span>
                ) : (
                  <span className="inline-flex items-center gap-1.5">
                    <Spinner className="w-3 h-3" />
                    <span>Live</span>
                  </span>
                )}
              </div>

              {streaming.typing && !streaming.text && streaming.steps.length === 0 && (
                <div className="flex items-center gap-2 text-muted-foreground" data-testid="typing-indicator">
                  {reducedMotion ? (
                    <span>Working</span>
                  ) : (
                    <>
                      <span className="w-1.5 h-1.5 rounded-full bg-foreground/70 animate-pulse" />
                      <span>Agent is reviewing your case...</span>
                    </>
                  )}
                </div>
              )}

              {streaming.steps.length > 0 && (
                <div className="space-y-2" data-testid="live-investigation-timeline">
                  <span className="text-[11px] text-muted-foreground block">
                    Investigation
                  </span>
                  {streaming.steps.map((step, idx) => {
                    const isLastActive =
                      idx === streaming.steps.length - 1 && !streaming.text && !streaming.badge;
                    return (
                      <div
                        key={`${step.tool_name}-${idx}`}
                        className="p-2.5 rounded bg-background border border-border text-[10px] font-mono space-y-1"
                      >
                        <div className="flex items-center justify-between text-emerald-400">
                          <span className="font-bold flex items-center gap-1.5">
                            {isLastActive && !reducedMotion ? (
                              <Spinner className="w-3 h-3 text-muted-foreground" />
                            ) : (
                              <CheckCircle2 className="w-3 h-3 shrink-0" />
                            )}
                            <span>{step.label || step.tool_name}</span>
                          </span>
                          <span className="text-muted-foreground">
                            {typeof step.duration_ms === "number" ? `${step.duration_ms} ms` : ""}
                          </span>
                        </div>
                        <div className="text-muted-foreground">
                          Outcome: <span className="text-foreground">{step.outcome}</span>
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {streaming.text && (
                <p className="leading-relaxed whitespace-pre-wrap" data-testid="streaming-reply-text">
                  {streaming.text}
                </p>
              )}

              {streaming.badge && (
                <div className="pt-1">
                  <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[10px] border border-border bg-foreground/[0.04] font-bold">
                    Decision: {streaming.badge.replace(/_/g, " ").toUpperCase()}
                  </span>
                </div>
              )}
            </div>
          </div>
        )}

        <div ref={messagesEndRef} />
      </div>

      {/* Customer Turn Input Bar */}
      <form onSubmit={handleSendMessage} className="flex gap-2 shrink-0 pt-2 border-t border-border">
        <input
          type="text"
          placeholder="Reply to agent or provide additional details..."
          value={inputMsg}
          onChange={(e) => setInputMsg(e.target.value)}
          disabled={sending}
          className="flex-1 h-11 px-4 bg-background border border-border rounded-full text-xs font-mono text-foreground focus:outline-none focus:border-foreground/50"
        />
        <button
          type="submit"
          disabled={sending || !inputMsg.trim()}
          className="h-11 px-6 rounded-full bg-foreground text-background text-xs font-mono font-medium hover:opacity-90 transition-opacity flex items-center gap-2 disabled:opacity-50"
        >
          <span>{sending ? (reducedMotion ? "Working" : "Processing...") : "Send"}</span>
          <Send className="w-3.5 h-3.5" />
        </button>
      </form>
    </div>
  );
}
