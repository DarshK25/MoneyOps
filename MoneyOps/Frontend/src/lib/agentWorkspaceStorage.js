const CHAT_PREFIX = "moneyops:agent-chat";
const VOICE_PREFIX = "moneyops:voice-history";
const PREFS_PREFIX = "moneyops:agent-prefs";

export const DEMO_ORG_ID = "00000000-0000-4000-8000-000000000201";
export const DEMO_USER_ID = "00000000-0000-4000-8000-000000000101";

function getStorageKey(prefix, scope) {
  return `${prefix}:${scope || "global"}`;
}

function readJson(key, fallback) {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? JSON.parse(raw) : fallback;
  } catch {
    return fallback;
  }
}

function writeJson(key, value) {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // ignore quota/storage issues
  }
}

export function listVoiceSessions(scope) {
  const sessions = readJson(getStorageKey(VOICE_PREFIX, scope), []);
  return Array.isArray(sessions) ? sessions : [];
}

export function saveVoiceSession(scope, session) {
  if (!session?.id) return;
  const existing = listVoiceSessions(scope).filter((item) => item?.id !== session.id);
  const next = [session, ...existing].slice(0, 30);
  writeJson(getStorageKey(VOICE_PREFIX, scope), next);
}

function normalizeSessions(value) {
  return Array.isArray(value) ? value.filter((item) => item && item.id) : [];
}

function sessionTimestamp(session) {
  const parsed = new Date(session?.updatedAt || session?.createdAt || 0).getTime();
  return Number.isNaN(parsed) ? 0 : parsed;
}

export function listChatSessions(scope) {
  return normalizeSessions(readJson(getStorageKey(CHAT_PREFIX, scope), []));
}

export function migrateChatSessions(targetScope, legacyScopes = []) {
  const targetKey = getStorageKey(CHAT_PREFIX, targetScope);
  const targetSessions = normalizeSessions(readJson(targetKey, []));
  const seen = new Set(targetSessions.map((session) => session.id));
  const merged = [...targetSessions];

  legacyScopes.forEach((scope) => {
    if (!scope || scope === targetScope) return;
    normalizeSessions(readJson(getStorageKey(CHAT_PREFIX, scope), [])).forEach((session) => {
      if (seen.has(session.id)) return;
      seen.add(session.id);
      merged.push(session);
    });
  });

  if (merged.length !== targetSessions.length) {
    merged.sort((a, b) => sessionTimestamp(b) - sessionTimestamp(a));
    writeJson(targetKey, merged.slice(0, 40));
  }

  return merged.slice(0, 40);
}

export function ensureDemoStarterSessions(scope, { isDemo = false } = {}) {
  const current = listChatSessions(scope);
  if (!isDemo || current.length > 0) return current;

  const now = new Date().toISOString();
  const starterTrace = [
    {
      agent: "workspace_context",
      step: "Loaded VoltNest Energy org profile, clients, invoices & ledger transactions",
      status: "success",
      duration_ms: 190,
    },
    {
      agent: "finance_executor",
      step: "Computed net profit, operating margin & 5-factor Business Health Score",
      status: "success",
      duration_ms: 340,
    },
    {
      agent: "collections_executor",
      step: "Identified overdue client balances across Kalyani, GreenMile & Sahyadri",
      status: "success",
      duration_ms: 280,
    },
    {
      agent: "compliance_executor",
      step: "Audited GSTIN compliance & flagged uncategorized ITC receipt gaps",
      status: "success",
      duration_ms: 230,
    },
    {
      agent: "response_synthesizer",
      step: "Generated visual KPI cards, category breakdown & client collection chart",
      status: "success",
      duration_ms: 360,
    },
  ];

  const starterSession = {
    id: "demo-starter-health-overview",
    title: "Hey there! How's our business doing?",
    createdAt: now,
    updatedAt: now,
    actions: starterTrace.map((step) => ({
      type: step.agent,
      title: step.agent.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()),
      message: step.step,
      status: "completed",
      durationMs: step.duration_ms,
      timestamp: now,
    })),
    messages: [
      {
        id: "demo-msg-user-1",
        role: "user",
        text: "Hey there! How's our business doing, also check client collections and expense health?",
        timestamp: now,
      },
      {
        id: "demo-msg-agent-1",
        role: "agent",
        text:
          "**VoltNest Energy Solutions Pvt. Ltd.** has strong underlying demand with **₹31,90,000+ billed** and healthy hardware & SaaS margins, while **overdue collections** and **uncategorized POS expenses** are holding your overall Business Health Score at **68/100 (Fair)**.\n\n" +
          "**Key Collaborative Takeaways:**\n" +
          "• **Collections Priority:** Indus Industrial & Sahyadri Logistics carry overdue receivables alongside Kalyani Tech Park's open balance — recovering overdue accounts immediately lifts Collection Efficiency.\n" +
          "• **Expense & ITC Hygiene:** Categorize uncategorized hardware/POS ledger entries and attach tax invoices via **Bank Statement CSV Import** to protect GST Input Tax Credit.",
        timestamp: now,
        duration_ms: 1400,
        reasoning_depth: 4,
        iterations: 2,
        agents_involved: ["finance_executor", "collections_executor", "compliance_executor"],
        trace_summary: starterTrace,
        trace_events: [],
        quality: { passed: true, score: 0.96 },
        visuals: [
          {
            type: "kpi_grid",
            title: "VoltNest Energy Live Snapshot",
            items: [
              { label: "Total Billed", value: "₹35,40,000", sub: "14 active invoices", tone: "emerald" },
              { label: "Collected", value: "₹24,60,000", sub: "69.5% realized", tone: "emerald" },
              { label: "Operating Expenses", value: "₹26,24,900", sub: "22 ledger items", tone: "amber" },
              { label: "Health Score", value: "68/100", sub: "Fair · 3 risks", tone: "amber" },
            ],
          },
          {
            type: "health_breakdown",
            title: "Business Health Breakdown (68/100 · Fair)",
            score: 68,
            grade: "Fair",
            factors: [
              { key: "collection_efficiency", label: "Collection Efficiency", score: 17, max: 25, pct: 68, status: "warning", detail: "69.5% of total billed value collected" },
              { key: "profitability", label: "Profitability & Margin", score: 21, max: 25, pct: 84, status: "good", detail: "Healthy operating margin across enterprise deployments" },
              { key: "overdue_risk", label: "Overdue Exposure", score: 9, max: 20, pct: 45, status: "risk", detail: "3 overdue client invoices tying up working capital" },
              { key: "expense_hygiene", label: "Expense & ITC Hygiene", score: 9, max: 15, pct: 60, status: "warning", detail: "Uncategorized POS expenses missing GSTIN invoice tags" },
              { key: "compliance_readiness", label: "Compliance & GST Readiness", score: 12, max: 15, pct: 80, status: "good", detail: "Active GST profile; GSTR-3B & TDS deadlines tracked" },
            ],
          },
          {
            type: "bar_chart",
            title: "Revenue vs Expenses Trend (₹)",
            xKey: "month",
            series: [
              { key: "revenue", label: "Revenue", color: "#4CBB17" },
              { key: "expenses", label: "Expenses", color: "#F59E0B" },
            ],
            data: [
              { month: "Oct 26", revenue: 1120000, expenses: 840000 },
              { month: "Nov 26", revenue: 1380000, expenses: 985000 },
              { month: "Dec 26", revenue: 1040000, expenses: 799900 },
            ],
          },
          {
            type: "donut_chart",
            title: "Expense Breakdown by Category",
            data: [
              { name: "Hardware", value: 1402000, color: "#4CBB17" },
              { name: "Salaries", value: 823000, color: "#60A5FA" },
              { name: "Rent", value: 272000, color: "#F59E0B" },
              { name: "Uncategorized", value: 51400, color: "#A78BFA" },
              { name: "Software", value: 42500, color: "#06B6D4" },
              { name: "Marketing", value: 34000, color: "#F97316" },
            ],
          },
          {
            type: "bar_chart",
            title: "Top Clients: Billed vs Collected (₹)",
            xKey: "name",
            series: [
              { key: "billed", label: "Billed", color: "#60A5FA" },
              { key: "paid", label: "Collected", color: "#4CBB17" },
              { key: "overdue", label: "Overdue", color: "#CD1C18" },
            ],
            data: [
              { name: "Kalyani Tech Park", billed: 1500000, paid: 1180000, overdue: 0 },
              { name: "MetroSquare Co.", billed: 720000, paid: 410000, overdue: 0 },
              { name: "GreenMile Mob.", billed: 610000, paid: 495000, overdue: 115000 },
              { name: "Indus Industrial", billed: 560000, paid: 0, overdue: 320000 },
              { name: "Sahyadri Logistics", billed: 510000, paid: 210000, overdue: 300000 },
            ],
          },
          {
            type: "action_chips",
            title: "Recommended Next Actions",
            items: [
              { label: "Review Overdue Invoices", path: "/invoices" },
              { label: "Open Transactions & CSV Import", path: "/transactions" },
              { label: "View Market Leads", path: "/market" },
              { label: "Check Cash Flow Forecast", path: "/cashflow" },
            ],
          },
        ],
      },
    ],
  };

  writeJson(getStorageKey(CHAT_PREFIX, scope), [starterSession]);
  return [starterSession];
}

export function saveChatSession(scope, session) {
  if (!session?.id) return;
  const existing = listChatSessions(scope).filter((item) => item?.id !== session.id);
  const next = [session, ...existing].slice(0, 40);
  writeJson(getStorageKey(CHAT_PREFIX, scope), next);
}

export function deleteChatSession(scope, id) {
  const next = listChatSessions(scope).filter((item) => item?.id !== id);
  writeJson(getStorageKey(CHAT_PREFIX, scope), next);
  return next;
}

export function loadChatPreferences(scope) {
  return readJson(getStorageKey(PREFS_PREFIX, scope), {
    tone: "concise",
    rememberContext: true,
    autoOpenActions: true,
  });
}

export function saveChatPreferences(scope, preferences) {
  writeJson(getStorageKey(PREFS_PREFIX, scope), preferences || {});
}
