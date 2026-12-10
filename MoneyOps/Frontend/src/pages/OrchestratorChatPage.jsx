import { useEffect, useMemo, useRef, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "@/lib/api";
import { useUser } from "@/contexts/AuthContext";
import {
  Activity,
  ArrowLeft,
  ArrowUp,
  Bot,
  Clock3,
  X,
  Loader2,
  MessageSquare,
  PanelLeft,
  Plus,
  RefreshCw,
  Send,
  Settings2,
  Trash2,
} from "lucide-react";
import { toast } from "sonner";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import { AiLoader } from "@/components/ui/ai-loader";
import { VisualResponseRenderer } from "@/components/chat/VisualResponseRenderer";
import { ChatWorkspaceSkeleton } from "@/components/ui/PageSkeletons";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DEMO_ORG_ID,
  deleteChatSession,
  ensureDemoStarterSessions,
  listChatSessions,
  loadChatPreferences,
  migrateChatSessions,
  saveChatPreferences,
  saveChatSession,
} from "@/lib/agentWorkspaceStorage";

function formatDateTime(value) {
  if (!value) return "No timestamp";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? "No timestamp" : parsed.toLocaleString();
}

function buildSessionTitle(messages) {
  const firstUserMessage = messages.find((message) => message.role === "user")?.text;
  if (!firstUserMessage) return "New conversation";
  return firstUserMessage.length > 42 ? `${firstUserMessage.slice(0, 42)}...` : firstUserMessage;
}

function extractActions(payload) {
  const actions = [];
  if (Array.isArray(payload?.trace_summary) && payload.trace_summary.length > 0) {
    payload.trace_summary.forEach((step) => {
      actions.push({
        type: step.operation || step.role || "agent_step",
        title: `${humanizeKey(step.agent || step.role || "Agent")} · ${humanizeKey(step.operation || "completed")}`,
        message: step.summary || "",
        durationMs: step.duration_ms || 0,
        status: step.status || "completed",
        timestamp: new Date().toISOString(),
      });
    });
    return actions;
  }
  if (payload?.ui_event?.type && payload.ui_event.type !== "execution_result") {
    actions.push({
      type: payload.ui_event.type,
      title: payload.ui_event.title || humanizeKey(payload.ui_event.type),
      message: payload.ui_event.message || "",
      path: payload.ui_event.path || "",
      timestamp: new Date().toISOString(),
    });
  }
  if (payload?.tool_called) {
    actions.push({
      type: payload.tool_called,
      title: humanizeKey(payload.tool_called),
      message: payload.intent || "",
      timestamp: new Date().toISOString(),
    });
  }
  return actions;
}

function renderFormattedText(text) {
  const lines = String(text || "").split("\n");
  return lines.map((line, lineIdx) => {
    const parts = line.split(/(\*\*[^*]+\*\*)/g);
    return (
      <span key={lineIdx} className="block min-h-[1.25rem]">
        {parts.map((part, pIdx) => {
          if (part.startsWith("**") && part.endsWith("**") && part.length > 4) {
            return (
              <strong key={pIdx} className="font-semibold text-white">
                {part.slice(2, -2)}
              </strong>
            );
          }
          return <span key={pIdx}>{part}</span>;
        })}
      </span>
    );
  });
}

const TRACE_EVENT_LIMIT = 14;

function tryParseJson(value) {
  if (typeof value !== "string") return value;
  const trimmed = value.trim();
  if (!trimmed) return value;

  const fenced = trimmed.match(/^```(?:json)?\s*([\s\S]*?)\s*```$/i);
  const candidate = fenced ? fenced[1].trim() : trimmed;
  if (!candidate.startsWith("{") && !candidate.startsWith("[")) return value;

  try {
    return JSON.parse(candidate);
  } catch {
    return value;
  }
}

function humanizeKey(key) {
  return String(key)
    .replace(/([a-z])([A-Z])/g, "$1 $2")
    .replace(/[_-]+/g, " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function formatStructuredValue(value) {
  if (value === null || value === undefined) return "";
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (Array.isArray(value)) {
    if (value.every((item) => ["string", "number", "boolean"].includes(typeof item))) {
      return value.join(", ");
    }
    return value.map((item, index) => `${index + 1}. ${formatStructuredValue(item)}`).join("\n");
  }
  if (typeof value === "object") {
    return Object.entries(value)
      .filter(([, item]) => item !== null && item !== undefined)
      .slice(0, 12)
      .map(([key, item]) => `${humanizeKey(key)}: ${formatStructuredValue(item)}`)
      .join("\n");
  }
  return String(value);
}

function normalizeAgentPayload(raw) {
  const parsed = tryParseJson(raw);
  if (typeof parsed === "string") {
    return { text: parsed, structured: null };
  }
  if (Array.isArray(parsed)) {
    return { text: formatStructuredValue(parsed), structured: parsed };
  }
  if (parsed && typeof parsed === "object") {
    const messageKeys = ["message", "text", "response", "summary", "answer", "content", "insight"];
    const messageKey = messageKeys.find((key) => typeof parsed[key] === "string" && parsed[key].trim());
    const text = messageKey ? parsed[messageKey] : formatStructuredValue(parsed);
    return { text: text || "I've processed that.", structured: parsed };
  }
  return { text: String(raw ?? "I've processed that."), structured: null };
}

function StructuredDetails({ data }) {
  if (!data || typeof data !== "object" || Array.isArray(data)) return null;
  const hiddenKeys = new Set(["message", "text", "response", "summary", "answer", "content", "ui_event"]);
  const entries = Object.entries(data)
    .filter(([key, value]) => {
      if (hiddenKeys.has(key)) return false;
      return ["string", "number", "boolean"].includes(typeof value);
    })
    .slice(0, 8);

  if (!entries.length) return null;

  return (
    <div className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {entries.map(([key, value]) => (
        <div key={key} className="rounded-xl border border-[#2A2A2A] bg-[#111111] px-3 py-2">
          <p className="text-[10px] font-semibold uppercase tracking-[0.16em] text-[#7A7A7A]">
            {humanizeKey(key)}
          </p>
          <p className="mt-1 break-words text-sm text-[#E6E6E6]">{formatStructuredValue(value)}</p>
        </div>
      ))}
    </div>
  );
}

function MessageTrace({ message }) {
  const [open, setOpen] = useState(false);
  const durationMs = Number(message.duration_ms || message.execution_time_ms || 0);
  const traceEvents = Array.isArray(message.trace_events)
    ? message.trace_events.slice(0, TRACE_EVENT_LIMIT)
    : [];
  const agents = Array.isArray(message.agents_involved) ? message.agents_involved : [];
  const quality = message.quality;
  const qualityStatus = quality?.verification_status || quality?.execution_status;
  const hasTrace = Boolean(
    message.reasoning || agents.length || traceEvents.length || qualityStatus || Number(message.iterations) > 0
  );

  if (!durationMs && !hasTrace) return null;

  return (
    <div className="mt-3 pl-4">
      <button
        type="button"
        onClick={() => setOpen((current) => !current)}
        className="flex items-center gap-2 text-sm text-[#B9B9B9] transition-colors hover:text-white"
      >
        <Clock3 className="h-4 w-4 text-[#A0A0A0]" />
        <span>
          {durationMs > 0 ? `Thought for ${(durationMs / 1000).toFixed(1)}s` : "Execution details"}
          <span className="ml-1 text-[#8A8A8A]">{open ? "v" : "›"}</span>
        </span>
      </button>

      {open && (
        <div className="mt-3 space-y-3 rounded-xl border border-[#242424] bg-[#101010] px-4 py-3 text-xs text-[#A8A8A8]">
          {message.reasoning && (
            <div>
              <p className="font-semibold uppercase tracking-[0.16em] text-[#7A7A7A]">Reasoning</p>
              <p className="mt-1 leading-5 text-[#D4D4D4]">{message.reasoning}</p>
            </div>
          )}

          <div className="flex flex-wrap gap-x-5 gap-y-2">
            {agents.length > 0 && (
              <p><span className="text-[#7A7A7A]">Agents:</span> {agents.join(", ")}</p>
            )}
            {Number(message.iterations) > 0 && (
              <p><span className="text-[#7A7A7A]">Iterations:</span> {message.iterations}</p>
            )}
            {qualityStatus && (
              <p><span className="text-[#7A7A7A]">Quality:</span> {qualityStatus}</p>
            )}
          </div>

          {traceEvents.length > 0 && (
            <ol className="space-y-2">
              {traceEvents.map((event, index) => (
                <li key={`${event.stage}-${event.name}-${index}`} className="flex gap-2">
                  <span className="mt-1.5 h-1.5 w-1.5 flex-none rounded-full bg-[#4CBB17]" />
                  <div className="min-w-0">
                    <p className="text-[#E6E6E6]">
                      {humanizeKey(event.stage || "step")}: {humanizeKey(event.name || "event")}
                      {event.duration_ms > 0 && (
                        <span className="ml-2 text-[#6F6F6F]">{event.duration_ms}ms</span>
                      )}
                    </p>
                    {event.status && event.status !== "ok" && (
                      <p className="text-[#8A8A8A]">Status: {event.status}</p>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </div>
  );
}

export default function OrchestratorChatPage() {
  const navigate = useNavigate();
  const { user } = useUser();
  const { userId: internalUserId, orgId: internalOrgId, loading: onboardingLoading } = useOnboardingStatus();

  // Keep the storage scope tied to the stable auth user id only. It must not
  // change when onboarding resolves (which is when org/internal ids appear),
  // otherwise previously saved conversations get orphaned under a new key.
  const stableUserId = user?.id || internalUserId || null;
  const storageScope = stableUserId ? `user:${stableUserId}` : "anonymous";
  const onboardingReady = !onboardingLoading && !!internalUserId && !!internalOrgId;
  const [hydrated, setHydrated] = useState(false);
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 768 : true
  );
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [activityOpen, setActivityOpen] = useState(() =>
    typeof window !== "undefined" ? window.innerWidth >= 1024 : true
  );
  const [businessSnapshot, setBusinessSnapshot] = useState(null);
  const [preferences, setPreferences] = useState({
    tone: "concise",
    rememberContext: true,
    autoOpenActions: true,
  });
  const messagesEndRef = useRef(null);
  const textareaRef = useRef(null);

  useEffect(() => {
    setHydrated(true);
  }, []);

  useEffect(() => {
    if (!hydrated || onboardingLoading) return;

    // Legacy keys used before the stable scope existed. Read and copy any
    // sessions found there so users do not lose history after this upgrade.
    const legacyScopes = [...new Set([
      `${internalOrgId || "org"}:${internalUserId || user?.id || "user"}`,
      `${internalOrgId || "org"}:${user?.id || "user"}`,
      `${internalOrgId || "org"}:${internalUserId || "user"}`,
      internalUserId || user?.id || "",
      "global",
    ].filter(Boolean))];

    const migratedSessions = migrateChatSessions(storageScope, legacyScopes);
    const isDemoWorkspace =
      internalOrgId === DEMO_ORG_ID ||
      user?.email === "demo@moneyops.in" ||
      user?.email === "recruiter@moneyops.in" ||
      (typeof window !== "undefined" && window.localStorage.getItem("moneyops_demo_session") === "true");
    const seededSessions = ensureDemoStarterSessions(storageScope, { isDemo: isDemoWorkspace });
    const storedSessions = seededSessions.length ? seededSessions : migratedSessions;
    setSessions(storedSessions);
    setActiveSessionId((current) =>
      storedSessions.find((session) => session.id === current)?.id || storedSessions[0]?.id || null
    );
    setPreferences(loadChatPreferences(storageScope));
  }, [hydrated, onboardingLoading, storageScope, internalOrgId, internalUserId, user?.id]);

  useEffect(() => {
    if (!hydrated || !onboardingReady) return;

    let cancelled = false;
    const unwrap = (result) => (result.status === "fulfilled" ? result.value?.data ?? null : null);

    Promise.allSettled([
      api.get("/api/finance-intelligence/metrics", { businessId: "1" }),
      api.get("/api/invoices/summary"),
      api.get("/api/clients", { page: 0, size: 25 }),
      api.get("/api/org/my"),
      api.get("/api/transactions", { page: 0, size: 25 }),
    ]).then(([metricsResult, invoicesResult, clientsResult, orgResult, txnsResult]) => {
      if (cancelled) return;

      const finance = unwrap(metricsResult);
      const invoiceSummary = unwrap(invoicesResult);
      const clientsPayload = unwrap(clientsResult);
      const orgPayload = unwrap(orgResult);
      const txnsPayload = unwrap(txnsResult);
      const clients = Array.isArray(clientsPayload)
        ? clientsPayload
        : clientsPayload?.content || clientsPayload?.items || [];
      const transactions = Array.isArray(txnsPayload)
        ? txnsPayload
        : txnsPayload?.content || txnsPayload?.items || [];

      if (!finance && !invoiceSummary && !clients.length && !orgPayload) return;

      setBusinessSnapshot({
        fetched_at: new Date().toISOString(),
        org: orgPayload?.data || orgPayload || null,
        finance: finance || null,
        invoice_summary: invoiceSummary || null,
        transactions_count: transactions.length,
        clients: clients.slice(0, 25).map((client) => ({
          id: client.id,
          name: client.name || client.clientName || client.companyName,
        })),
      });
    }).catch(() => {});

    return () => {
      cancelled = true;
    };
  }, [hydrated, onboardingReady, internalOrgId, internalUserId]);

  const activeSession = useMemo(
    () => sessions.find((session) => session.id === activeSessionId) || null,
    [activeSessionId, sessions]
  );
  const activityFeed = activeSession?.actions || [];

  // Message history for up/down arrow navigation
  const [historyIndex, setHistoryIndex] = useState(-1);
  const userMessageHistory = activeSession?.messages?.filter(m => m.role === "user").map(m => m.text) || [];

  // Keyboard handler for Enter to send, Shift+Enter for newline, Up/Down for history
  const handleKeyDown = useCallback((e) => {
    const isShift = e.shiftKey;
    const isEnter = e.key === "Enter";
    const isUp = e.key === "ArrowUp";
    const isDown = e.key === "ArrowDown";

    // Enter to send, Shift+Enter for newline
    if (isEnter && !isShift) {
      e.preventDefault();
      if (draft.trim() && !sending) {
        handleSend();
      }
      return;
    }

    // Up arrow - previous message
    if (isUp && userMessageHistory.length > 0) {
      e.preventDefault();
      if (historyIndex === -1) {
        setHistoryIndex(userMessageHistory.length - 1);
      } else if (historyIndex > 0) {
        setHistoryIndex(historyIndex - 1);
      }
      if (historyIndex !== -1) {
        setDraft(userMessageHistory[historyIndex]);
      }
      return;
    }

    // Down arrow - next message or clear
    if (isDown && userMessageHistory.length > 0) {
      e.preventDefault();
      if (historyIndex === -1) return;
      if (historyIndex < userMessageHistory.length - 1) {
        setHistoryIndex(historyIndex + 1);
        setDraft(userMessageHistory[historyIndex + 1]);
      } else {
        setHistoryIndex(-1);
        setDraft("");
      }
      return;
    }
  }, [draft, sending, handleSend, historyIndex, userMessageHistory]);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    textarea.style.height = "0px";
    textarea.style.height = `${Math.min(textarea.scrollHeight, 220)}px`;
  }, [draft]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [activeSession?.messages?.length, sending]);

  function persistSessions(nextSessions, nextActiveId = activeSessionId) {
    setSessions(nextSessions);
    setActiveSessionId(nextActiveId);
  }

  function createSession(seedMessage = "") {
    const timestamp = new Date().toISOString();
    const session = {
      id: `chat-${Date.now()}`,
      title: seedMessage ? buildSessionTitle([{ role: "user", text: seedMessage }]) : "New conversation",
      createdAt: timestamp,
      updatedAt: timestamp,
      messages: [],
      actions: [],
    };
    saveChatSession(storageScope, session);
    const nextSessions = [session, ...sessions.filter((item) => item.id !== session.id)];
    persistSessions(nextSessions, session.id);
    return session;
  }

  function updateSession(sessionId, updater) {
    const sourceSessions = listChatSessions(storageScope);
    const sessionPool = sourceSessions.length ? sourceSessions : sessions;
    const current = sessionPool.find((session) => session.id === sessionId);
    if (!current) return null;
    const next = updater(current);
    saveChatSession(storageScope, next);
    const nextSessions = [next, ...sessionPool.filter((session) => session.id !== sessionId)];
    persistSessions(nextSessions, sessionId);
    return next;
  }

  function handleNewConversation() {
    createSession();
    setDraft("");
    toast.success("New conversation ready");
  }

  function handleDeleteConversation(sessionId) {
    const session = sessions.find((item) => item.id === sessionId);
    const label = session?.title || "this conversation";
    const confirmed = window.confirm(`Delete ${label}? This chat history will be removed from this browser.`);
    if (!confirmed) {
      toast.message("Deletion cancelled");
      return;
    }
    const nextStored = deleteChatSession(storageScope, sessionId);
    const nextActive = activeSessionId === sessionId ? nextStored[0]?.id || null : activeSessionId;
    persistSessions(nextStored, nextActive);
    toast.success("Conversation deleted");
  }

  function handlePreferenceChange(key, value) {
    const nextPreferences = { ...preferences, [key]: value };
    setPreferences(nextPreferences);
    saveChatPreferences(storageScope, nextPreferences);
  }

  async function handleSend(rawText, options = {}) {
    const { appendUserMessage = true, retryErrorMessageId = null } = options;
    const text = (typeof rawText === "string" ? rawText : draft).trim();
    if (!text || sending) return;
    if (onboardingLoading) {
      toast.message("Workspace is still loading. Please try again in a moment.");
      return;
    }
    if (!internalUserId || !internalOrgId) {
      toast.error("Your workspace is not ready yet. Finish onboarding to start chatting.");
      return;
    }
    const startedAt = Date.now();

    const session = activeSession || createSession();

    if (appendUserMessage) {
      const userMessage = {
        id: `msg-user-${Date.now()}`,
        role: "user",
        text,
        timestamp: new Date().toISOString(),
      };

      updateSession(session.id, (current) => {
        const messages = [...(current.messages || []), userMessage];
        return {
          ...current,
          messages,
          updatedAt: userMessage.timestamp,
          title: buildSessionTitle(messages),
        };
      });

      setDraft("");
    } else if (retryErrorMessageId) {
      // Retry keeps the original user message; only the error bubble is cleared.
      updateSession(session.id, (current) => ({
        ...current,
        messages: (current.messages || []).filter((message) => message.id !== retryErrorMessageId),
        updatedAt: new Date().toISOString(),
      }));
    }

    setHistoryIndex(-1);
    setSending(true);

    const conversationHistory = preferences.rememberContext
      ? (session.messages || [])
          .filter((message) => message.role === "user" || message.role === "agent")
          .slice(-8)
          .map((message) => ({
            role: message.role === "agent" ? "assistant" : "user",
            content: message.text,
          }))
      : [];

    try {
      const response = await api.post("/api/v1/agent/chat", {
        message: text,
        session_id: session.id,
        org_id: internalOrgId,
        user_id: internalUserId,
        business_id: "1",
        context: {
          channel: "chat",
          agent_type: "orchestrator",
          preferences,
          conversation_history: conversationHistory,
          business_snapshot: businessSnapshot,
        },
      });

      const payload = response.data;
      const normalized = normalizeAgentPayload(payload?.message ?? payload?.response);

      const actions = extractActions(payload);
      const agentMessage = {
        id: `msg-agent-${Date.now()}`,
        role: "agent",
        text: normalized.text,
        structured: normalized.structured,
        visuals: Array.isArray(payload.visuals) ? payload.visuals : [],
        trace_summary: Array.isArray(payload.trace_summary) ? payload.trace_summary : [],
        timestamp: new Date().toISOString(),
        actions,
        reasoning_depth: Number(payload.reasoning_depth || (actions.length > 0 ? 1 : 0)),
        duration_ms: Number(payload.duration_ms || payload.execution_time_ms || Date.now() - startedAt),
        trace_events: Array.isArray(payload.trace_events)
          ? payload.trace_events.slice(0, TRACE_EVENT_LIMIT)
          : [],
        reasoning: typeof payload.reasoning === "string" ? payload.reasoning : "",
        agents_involved: Array.isArray(payload.agents_involved) ? payload.agents_involved : [],
        iterations: Number(payload.iterations || 0),
        quality: payload.quality || null,
      };

      updateSession(session.id, (current) => {
        const messages = [...current.messages, agentMessage];
        return {
          ...current,
          messages,
          actions: [...(current.actions || []), ...actions].slice(-30),
          updatedAt: agentMessage.timestamp,
          title: buildSessionTitle(messages),
        };
      });

      if (payload.ui_event) {
        window.dispatchEvent(new CustomEvent("voice:agent-action", {
          detail: {
            type: payload.ui_event.type,
            title: payload.ui_event.title || payload.tool_called || "Agent action",
            message: payload.ui_event.message || payload.intent || "",
            timestamp: new Date().toISOString(),
            path: payload.ui_event.path || "",
          },
        }));
      }

      if (payload.ui_event && preferences.autoOpenActions) {
        window.dispatchEvent(new CustomEvent("voice:manual_ui_event", { detail: payload.ui_event }));
      }

      if (!payload.success) {
        toast.warning("The agent responded, but the action did not fully complete.");
      }
    } catch (error) {
      console.error("Failed to send chat message", error);
      // Preserve the user message and add a retryable error bubble instead of
      // silently dropping the turn.
      const errorMessage = {
        id: `msg-error-${Date.now()}`,
        role: "error",
        text: "Couldn't reach the orchestrator. Your message is saved in this browser — retry when you're ready.",
        retryText: text,
        timestamp: new Date().toISOString(),
      };
      updateSession(session.id, (current) => {
        const messages = [...(current.messages || []), errorMessage];
        return {
          ...current,
          messages,
          updatedAt: errorMessage.timestamp,
        };
      });
      toast.error("Failed to send message. Your message is saved — you can retry.");
    } finally {
      setSending(false);
    }
  }

  async function handleRetry(message) {
    if (sending || !message?.retryText) return;
    await handleSend(message.retryText, {
      appendUserMessage: false,
      retryErrorMessageId: message.id,
    });
  }

  if (!hydrated || onboardingLoading) {
    return <ChatWorkspaceSkeleton />;
  }

  return (
    <div className="h-[100dvh] w-full overflow-hidden bg-[#0B0B0B] text-white">
      <div className="relative flex h-[100dvh] w-full overflow-hidden">
        {sidebarOpen && (
          <>
            <div
              className="fixed inset-0 z-30 bg-black/65 md:hidden"
              onClick={() => setSidebarOpen(false)}
            />
            <aside className="flex h-full w-[86vw] max-w-[320px] flex-none flex-col border-r border-[#2A2A2A] bg-[#111111] max-md:fixed max-md:inset-y-0 max-md:left-0 max-md:z-40 max-md:shadow-2xl">
              <div className="flex items-center justify-between border-b border-[#2A2A2A] px-4 py-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wide text-[#A0A0A0]">Chat Workspace</p>
                  <h1 className="mt-1 text-lg font-semibold text-white">Browser History</h1>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => {
                      handleNewConversation();
                      if (typeof window !== "undefined" && window.innerWidth < 768) setSidebarOpen(false);
                    }}
                    className="rounded-lg border border-[#2A2A2A] p-2 text-[#A0A0A0] transition-colors hover:text-white"
                    title="New conversation"
                  >
                    <Plus className="h-4 w-4" />
                  </button>
                  <button
                    onClick={() => setSidebarOpen(false)}
                    className="rounded-lg border border-[#2A2A2A] p-2 text-[#A0A0A0] transition-colors hover:text-white md:hidden"
                    aria-label="Close history sidebar"
                  >
                    <X className="h-4 w-4" />
                  </button>
                </div>
              </div>

              <div className="flex-1 space-y-2 overflow-y-auto p-3">
                {sessions.length === 0 ? (
                  <div className="rounded-xl border border-dashed border-[#2A2A2A] p-4 text-sm text-[#A0A0A0]">
                    No saved chats in this browser yet. Start the first one from the composer. Chats are stored locally on this device.
                  </div>
                ) : (
                  sessions.map((session) => (
                    <div
                      key={session.id}
                      className={`rounded-xl border p-3 transition-all ${
                        activeSessionId === session.id ? "border-[#4CBB1740] bg-[#4CBB1710]" : "border-[#2A2A2A] bg-[#151515]"
                      }`}
                    >
                      <button
                        onClick={() => {
                          setActiveSessionId(session.id);
                          if (typeof window !== "undefined" && window.innerWidth < 768) setSidebarOpen(false);
                        }}
                        className="w-full text-left"
                      >
                        <div className="flex items-center gap-2">
                          <MessageSquare className="h-4 w-4 flex-none text-[#4CBB17]" />
                          <p className="truncate text-sm font-semibold text-white">{session.title}</p>
                        </div>
                        <p className="mt-2 text-xs text-[#A0A0A0]">{formatDateTime(session.updatedAt)}</p>
                        <p className="mt-1 text-xs text-[#A0A0A0]">{session.messages?.length || 0} messages</p>
                      </button>
                      <div className="mt-3 flex justify-end">
                        <button
                          onClick={() => handleDeleteConversation(session.id)}
                          className="rounded-md p-1.5 text-[#A0A0A0] transition-colors hover:bg-[#1F1F1F] hover:text-[#CD1C18]"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  ))
                )}
              </div>

              <div className="border-t border-[#2A2A2A] p-3">
                <button
                  onClick={() => setSettingsOpen(true)}
                  className="flex w-full items-center justify-center gap-2 rounded-lg bg-[#151515] px-3 py-2 text-sm text-[#A0A0A0] transition-colors hover:text-white"
                >
                  <Settings2 className="h-4 w-4" />
                  Settings
                </button>
              </div>
            </aside>
          </>
        )}

        <main className="flex h-full min-w-0 flex-1 flex-col">
          <div className="flex items-center justify-between gap-2 border-b border-[#2A2A2A] px-3 py-3 sm:px-5 sm:py-4">
            <div className="flex min-w-0 items-center gap-2 sm:gap-3">
              <button
                onClick={() => navigate("/agent")}
                className="flex-none rounded-lg border border-[#2A2A2A] p-2 text-[#A0A0A0] transition-colors hover:text-white"
                aria-label="Back to Agent Hub"
              >
                <ArrowLeft className="h-4 w-4" />
              </button>
              <button
                onClick={() => setSidebarOpen((current) => !current)}
                className="flex-none rounded-lg border border-[#2A2A2A] p-2 text-[#A0A0A0] transition-colors hover:text-white"
                aria-label="Toggle chat history"
              >
                <PanelLeft className="h-4 w-4" />
              </button>
              <div className="min-w-0">
                <h2 className="truncate text-base font-semibold text-white sm:text-lg">Orchestrator Chat</h2>
                <p className="hidden text-xs text-[#A0A0A0] sm:block sm:text-sm">Chat with your MoneyOps assistant. History is saved in this browser on this device.</p>
              </div>
            </div>
            <div className="flex flex-none items-center gap-2">
              <div className="hidden max-w-[260px] truncate rounded-full border border-[#4CBB1740] bg-[#4CBB1710] px-3 py-1 text-xs text-[#4CBB17] md:block">
                {activeSession ? activeSession.title : "No active conversation"}
              </div>
              <button
                type="button"
                onClick={() => setActivityOpen((current) => !current)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition-colors ${
                  activityOpen
                    ? "border-[#4CBB1740] bg-[#4CBB1715] text-[#4CBB17]"
                    : "border-[#2A2A2A] text-[#A0A0A0] hover:text-white"
                }`}
              >
                <Activity className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Trace</span>
                {activityFeed.length > 0 && (
                  <span className="rounded bg-[#1F1F1F] px-1.5 py-0.5 text-[10px] text-white">
                    {activityFeed.length}
                  </span>
                )}
              </button>
            </div>
          </div>

          <div className="flex min-h-0 flex-1 overflow-hidden">
            <section className="flex min-h-0 min-w-0 flex-1 flex-col">
              <div className="flex-1 overflow-y-auto px-3 py-4 sm:px-5 sm:py-5">
                <div className="mx-auto flex w-full max-w-4xl flex-col gap-1 pb-6">
                {!activeSession || activeSession.messages.length === 0 ? (
                  <div className="flex h-full min-h-[280px] flex-col items-center justify-center rounded-2xl border border-dashed border-[#2A2A2A] bg-[#111111] p-6 text-center sm:min-h-[360px]">
                    <Bot className="mb-3 h-10 w-10 text-[#2A2A2A]" />
                    <p className="text-sm text-[#A0A0A0]">Start a conversation here for chat-based orchestrator actions.</p>
                  </div>
                ) : (
                  activeSession.messages.map((message) => {
                    const isUser = message.role === "user";
                    const isError = message.role === "error";
                    return (
                      <div
                        key={message.id}
                        className={`flex border-b border-[#161616] py-4 sm:py-5 ${isUser ? "justify-end" : "justify-start"}`}
                      >
                        <div
                          className={`w-full min-w-0 max-w-full px-1 md:max-w-[760px] ${
                            isUser ? "md:w-auto text-white" : isError ? "text-[#FCA5A5]" : "text-[#E6E6E6]"
                          }`}
                        >
                          <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.22em] text-[#7A7A7A]">
                            {isUser ? "You" : isError ? "Delivery failed" : "Orchestrator"}
                          </div>
                          <div
                            className={`${
                              isUser
                                ? "rounded-l-2xl rounded-r-md border border-[#4CBB1730] bg-[#4CBB170D] px-4 py-3 shadow-[0_10px_30px_rgba(76,187,23,0.08)]"
                                : isError
                                  ? "rounded-xl border border-[#CD1C1840] bg-[#CD1C1810] px-4 py-3"
                                  : "border-l border-[#4CBB1735] pl-4"
                            }`}
                          >
                            <div className="space-y-1 text-sm leading-7">
                              {message.role === "agent" ? renderFormattedText(message.text) : <p className="whitespace-pre-wrap">{message.text}</p>}
                            </div>
                            {message.role === "agent" && <VisualResponseRenderer visuals={message.visuals} />}
                            {message.role === "agent" && !message.visuals?.length && <StructuredDetails data={message.structured} />}
                            {isError && message.retryText && (
                              <button
                                type="button"
                                onClick={() => handleRetry(message)}
                                disabled={sending}
                                className="mt-3 inline-flex items-center gap-1 rounded-lg border border-[#CD1C1850] px-3 py-1.5 text-xs font-medium text-[#FCA5A5] transition-colors hover:bg-[#CD1C1815] disabled:opacity-50"
                              >
                                <RefreshCw className="h-3.5 w-3.5" /> Retry
                              </button>
                            )}
                          </div>
                          {message.role === "agent" && <MessageTrace message={message} />}
                          <p className={`mt-3 text-[11px] ${isUser ? "text-[#7FAE6D]" : isError ? "text-[#CD1C18]" : "text-[#707070]"}`}>
                            {formatDateTime(message.timestamp)}
                          </p>
                        </div>
                      </div>
                    );
                  })
                )}
                {sending && (
                  <div className="flex justify-start border-b border-[#161616] py-5">
                    <div className="max-w-[760px] border-l border-[#4CBB1735] pl-4">
                      <div className="mb-2 text-[11px] font-semibold uppercase tracking-[0.22em] text-[#7A7A7A]">
                        Orchestrator
                      </div>
                      <AiLoader text="Generating" size={118} className="justify-start py-3" />
                    </div>
                  </div>
                )}
                <div ref={messagesEndRef} />
                </div>
              </div>

              <div className="border-t border-[#161616] bg-[linear-gradient(180deg,rgba(11,11,11,0.2),#0B0B0B_22%)] px-3 pb-3 pt-2 sm:px-5 sm:pb-5 sm:pt-3">
                <div className="mx-auto w-full max-w-4xl rounded-[28px] border border-[#2A2A2A] bg-[#111111] p-3 shadow-[0_-10px_40px_rgba(0,0,0,0.35)]">
                  <textarea
                    ref={textareaRef}
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={handleKeyDown}
                    placeholder="Ask the orchestrator to create invoices, summarize collections, check compliance, run market updates, or act on workspace data..."
                    className="max-h-[220px] min-h-[72px] w-full resize-none overflow-y-auto bg-transparent px-1 py-1 text-sm text-white outline-none placeholder:text-[#666666]"
                  />
                  <div className="mt-3 flex items-center justify-between gap-3">
                    <p className={`text-xs ${onboardingReady ? "text-[#A0A0A0]" : "text-[#FFB300]"}`}>
                      {onboardingReady
                        ? "History is saved in this browser only."
                        : "Workspace setup is incomplete — finish onboarding to chat."}
                    </p>
                    <button
                      onClick={() => handleSend()}
                      disabled={!draft.trim() || sending || !onboardingReady}
                      title={!onboardingReady ? "Finish onboarding to send messages" : undefined}
                      className="mo-btn-primary flex items-center gap-2 disabled:opacity-50"
                    >
                      {sending ? (
                        <span className="relative flex h-4 w-4 items-center justify-center">
                          <span className="absolute inset-0 rounded-full border border-white/35 border-t-white animate-spin" />
                        </span>
                      ) : (
                        <Send className="h-4 w-4" />
                      )}
                      Send
                    </button>
                  </div>
                </div>
              </div>
            </section>

            {activityOpen && (
              <>
                <div
                  className="fixed inset-0 z-30 bg-black/65 lg:hidden"
                  onClick={() => setActivityOpen(false)}
                />
                <aside className="flex h-full w-[88vw] max-w-[340px] flex-none flex-col border-l border-[#2A2A2A] bg-[#101010] max-lg:fixed max-lg:inset-y-0 max-lg:right-0 max-lg:z-40 max-lg:shadow-2xl">
                <div className="border-b border-[#1D1D1D] px-4 py-4">
                  <div className="flex items-center justify-between gap-3">
                    <div>
                      <p className="text-[11px] font-semibold uppercase tracking-[0.22em] text-[#4CBB17]">Activity</p>
                      <h3 className="mt-1 text-lg font-semibold text-white">Agent trace</h3>
                    </div>
                    <div className="flex items-center gap-3">
                      <span className="text-xs text-[#7A7A7A]">
                        {activityFeed.length} event{activityFeed.length === 1 ? "" : "s"}
                      </span>
                      <button
                        type="button"
                        onClick={() => setActivityOpen(false)}
                        className="rounded-md p-1 text-[#8A8A8A] transition-colors hover:bg-[#171717] hover:text-white"
                      >
                        <X className="h-4 w-4" />
                      </button>
                    </div>
                  </div>
                </div>

                <div className="flex-1 space-y-3 overflow-y-auto px-4 py-4">
                  {activityFeed.length === 0 ? (
                    <div className="rounded-2xl border border-dashed border-[#2A2A2A] px-4 py-5 text-sm text-[#888888]">
                      Agent activity will appear here as soon as a response opens workspace flows.
                    </div>
                  ) : (
                    activityFeed
                      .slice()
                      .reverse()
                      .map((action, index) => (
                        <div key={`${action.type}-${action.timestamp}-${index}`} className="relative pl-5">
                          <span
                            className={`absolute left-0 top-2 h-2.5 w-2.5 rounded-full ${
                              action.status === "attention" ? "bg-[#F59E0B]" : "bg-[#4CBB17]"
                            }`}
                          />
                          <div className="rounded-2xl border border-[#1D1D1D] bg-[#131313] px-4 py-3">
                            <div className="flex items-center justify-between gap-2">
                              <p className="text-xs font-semibold text-white">{action.title}</p>
                              {action.durationMs > 0 && (
                                <span className="rounded bg-[#1F1F1F] px-1.5 py-0.5 text-[10px] text-[#8A8A8A]">
                                  {action.durationMs}ms
                                </span>
                              )}
                            </div>
                            {action.message ? <p className="mt-1.5 line-clamp-3 text-xs leading-5 text-[#9A9A9A]">{action.message}</p> : null}
                            {action.path ? <p className="mt-1.5 text-[11px] text-[#60A5FA]">{action.path}</p> : null}
                            <p className="mt-1.5 text-[10px] text-[#6F6F6F]">{formatDateTime(action.timestamp)}</p>
                          </div>
                        </div>
                      ))
                  )}
                </div>
              </aside>
              </>
            )}
          </div>
        </main>
      </div>

      <Dialog open={settingsOpen} onOpenChange={setSettingsOpen}>
        <DialogContent className="border-[#2A2A2A] bg-[#111111] text-white sm:max-w-[460px]">
          <DialogHeader>
            <DialogTitle className="text-white">Chat Settings</DialogTitle>
            <DialogDescription className="text-[#A0A0A0]">
              Tune how the orchestrator responds and whether chat actions should open workspace flows automatically.
            </DialogDescription>
          </DialogHeader>

          <div className="space-y-4">
            <div className="rounded-xl border border-[#2A2A2A] bg-[#151515] p-4">
              <label className="mb-2 block text-xs font-semibold uppercase tracking-wide text-[#A0A0A0]">Response style</label>
              <select
                value={preferences.tone}
                onChange={(event) => handlePreferenceChange("tone", event.target.value)}
                className="w-full rounded-lg border border-[#2A2A2A] bg-[#111111] px-3 py-2 text-sm text-white outline-none"
              >
                <option value="concise">Concise</option>
                <option value="balanced">Balanced</option>
                <option value="detailed">Detailed</option>
              </select>
            </div>

            <div className="rounded-xl border border-[#2A2A2A] bg-[#151515] p-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-white">Remember context</p>
                  <p className="mt-1 text-xs text-[#A0A0A0]">Keep prior turns in the same session when you send the next message.</p>
                </div>
                <input
                  type="checkbox"
                  checked={preferences.rememberContext}
                  onChange={(event) => handlePreferenceChange("rememberContext", event.target.checked)}
                  className="h-4 w-4 accent-[#4CBB17]"
                />
              </div>
            </div>

            <div className="rounded-xl border border-[#2A2A2A] bg-[#151515] p-4">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-white">Auto-run UI actions</p>
                  <p className="mt-1 text-xs text-[#A0A0A0]">Open invoice and client flows automatically when the response includes one.</p>
                </div>
                <input
                  type="checkbox"
                  checked={preferences.autoOpenActions}
                  onChange={(event) => handlePreferenceChange("autoOpenActions", event.target.checked)}
                  className="h-4 w-4 accent-[#4CBB17]"
                />
              </div>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
