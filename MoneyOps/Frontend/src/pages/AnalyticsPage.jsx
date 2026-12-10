import { useState, useEffect } from "react";
import {
    BarChart3,
    TrendingUp,
    TrendingDown,
    Target,
    Loader2,
    RefreshCw,
    Info,
    Lightbulb,
    AlertTriangle,
    Zap,
} from "lucide-react";
import { toast } from "sonner";
import { InteractiveTrendCard } from "@/components/ui/trend-card";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import { api } from "@/lib/api";
import { parseAppDate } from "@/lib/dateTime";
import { formatDate } from "@/lib/utils";
import { useUser } from "@/contexts/AuthContext";

const FALLBACK_DATA = {
    kpis: [
        { name: "Total Revenue", value: "₹0", trend: "neutral", change: "0%" },
        { name: "Net Profit", value: "₹0", trend: "neutral", change: "0%" },
        { name: "Expenses", value: "₹0", trend: "neutral", change: "0%" },
        { name: "Active Clients", value: "0", trend: "neutral", change: "0%" },
    ],
    revenueByCategory: [],
    monthlyTrends: [
        { month: "Jan", revenue: 0, expenses: 0 },
        { month: "Feb", revenue: 0, expenses: 0 },
        { month: "Mar", revenue: 0, expenses: 0 },
    ],
    clientMetrics: [
        { metric: "Client Retention Rate", value: 0, target: 95, percentage: 0 },
        { metric: "On-time Payment Rate", value: 0, target: 90, percentage: 0 },
        { metric: "Avg Project Value", value: "₹0", target: "₹3.0L", percentage: 0 },
        { metric: "New Leads / Month", value: 0, target: 20, percentage: 0 },
    ],
};

function formatInr(value) {
    return `₹${Number(value || 0).toLocaleString("en-IN")}`;
}

function monthKey(value) {
    const date = parseAppDate(value);
    if (!date) return null;
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
}

function buildLastThreeMonths() {
    const now = new Date();
    const result = [];
    for (let offset = 2; offset >= 0; offset -= 1) {
        const date = new Date(now.getFullYear(), now.getMonth() - offset, 1);
        result.push({
            key: monthKey(date),
            month: date.toLocaleString("en-US", { month: "short" }),
            revenue: 0,
            expenses: 0,
        });
    }
    return result;
}

export default function AnalyticsPage() {
    const { userId, orgId } = useOnboardingStatus();
    const { user } = useUser();
    const [data, setData] = useState(null);
    const [orgName, setOrgName] = useState("Your Business");
    const [loading, setLoading] = useState(true);
    const [aiInsights, setAiInsights] = useState([]);
    const [aiLoading, setAiLoading] = useState(false);
    const [aiError, setAiError] = useState("");
    const [aiAttempt, setAiAttempt] = useState(0);

    useEffect(() => {
        if (user?.id) {
            fetchAnalytics();
            fetchOrgName();
        }
    }, [orgId, userId, user?.id]);

    const fetchOrgName = async () => {
        if (!userId) return;
        try {
            const result = await api.get("/api/org/my");
            const org = result.data?.data ?? result.data;
            setOrgName(org?.legalName || org?.name || "Your Business");
        } catch (err) {
            console.error("Failed to fetch org name", err);
        }
    };

    const fetchAnalytics = async () => {
        try {
            setLoading(true);

            const [metrics, budget, clientsData, invoicesData, transactionsData] = await Promise.all([
                api.get("/api/finance-intelligence/metrics", { businessId: 1 }).catch(() => null),
                api.get("/api/finance-intelligence/budget", { businessId: 1 }).catch(() => null),
                api.get("/api/clients").catch(() => ({ content: [] })),
                api.get("/api/invoices").catch(() => ({ content: [] })),
                api.get("/api/transactions").catch(() => ({ content: [] })),
            ]);

            const clients = clientsData?.data?.content || clientsData?.content || clientsData?.data || clientsData || [];
            const invoices = invoicesData?.data?.content || invoicesData?.content || invoicesData?.data || invoicesData || [];
            const transactions = transactionsData?.data?.content || transactionsData?.content || transactionsData?.data || transactionsData || [];

            const today = new Date();
            today.setHours(0, 0, 0, 0);
            const openInvoices = invoices
                .filter((invoice) => !["PAID", "CANCELLED"].includes(String(invoice.status || "").toUpperCase()))
                .map((invoice) => {
                    const total = Number(invoice.totalAmount ?? invoice.amount ?? 0);
                    const paid = Number(invoice.paidAmount ?? 0);
                    const outstanding = Math.max(0, total - paid);
                    const due = parseAppDate(invoice.dueDate);
                    const status = String(invoice.status || "OPEN").toUpperCase();
                    return {
                        description: `${invoice.clientName || "Client"} - ${invoice.invoiceNumber || "Invoice"}`,
                        status,
                        outstanding,
                        dueDate: due,
                        isOverdue: status === "OVERDUE" || (due ? due < today : false),
                    };
                })
                .filter((invoice) => invoice.outstanding > 0);
            const overdueInvoices = openInvoices.filter((invoice) => invoice.isOverdue);

            const m = metrics?.data || metrics;
            const revenue = Number(m?.revenue || 0);
            const expenses = Number(m?.expenses || 0);
            const netProfit = Number(m?.netProfit || 0);
            const collectionRate = Number(m?.collectionRate || 0);
            const paidCount = Number(m?.paidCount || 0);
            const totalInvoices = Number(m?.totalInvoices || 0);
            const totalClients = Array.isArray(clients) ? clients.length : 0;

            const kpis = [
                { name: "Total Revenue", value: `₹${revenue.toLocaleString("en-IN")}`, trend: revenue > 0 ? "up" : "neutral", change: revenue > 0 ? `+${collectionRate.toFixed(0)}% collected` : "0%" },
                { name: "Net Profit", value: `₹${netProfit.toLocaleString("en-IN")}`, trend: netProfit > 0 ? "up" : netProfit < 0 ? "down" : "neutral", change: revenue > 0 ? `${((netProfit / revenue) * 100).toFixed(1)}% margin` : "0%" },
                { name: "Expenses", value: `₹${expenses.toLocaleString("en-IN")}`, trend: expenses > 0 ? "down" : "neutral", change: revenue > 0 ? `${((expenses / revenue) * 100).toFixed(1)}% of revenue` : "0%" },
                { name: "Active Clients", value: String(totalClients), trend: totalClients > 0 ? "up" : "neutral", change: `${totalInvoices} invoices` },
            ];

            const budgetItems = budget?.items || [];
            const revenueByCategory = budgetItems.length > 0
                ? budgetItems.map((item) => ({
                    category: item.category,
                    amount: item.actual || 0,
                    percentage: budget.totalActual > 0 ? Math.round((item.actual / budget.totalActual) * 100) : 0,
                }))
                : FALLBACK_DATA.revenueByCategory;

            const trendTemplate = buildLastThreeMonths();
            const trendIndex = Object.fromEntries(trendTemplate.map((item) => [item.key, item]));

            invoices.forEach((invoice) => {
                const key = monthKey(invoice.issueDate || invoice.createdAt || invoice.updatedAt);
                if (!key || !trendIndex[key]) return;
                trendIndex[key].revenue += Number(invoice.totalAmount || invoice.amount || 0);
            });

            transactions.forEach((transaction) => {
                const key = monthKey(transaction.transactionDate || transaction.date || transaction.createdAt);
                if (!key || !trendIndex[key]) return;
                const type = String(transaction.type || "").toUpperCase();
                const amount = Math.abs(Number(transaction.amount || 0));
                if (type === "INCOME") {
                    trendIndex[key].revenue += amount;
                } else {
                    trendIndex[key].expenses += amount;
                }
            });

            const monthlyTrends = trendTemplate.map((item) => ({
                month: item.month,
                revenue: item.revenue,
                expenses: item.expenses,
            }));

            const paymentRate = totalInvoices > 0 ? Math.round((paidCount / totalInvoices) * 100) : 0;
            const avgValue = totalClients > 0 ? Math.round(revenue / totalClients) : 0;

            const clientMetrics = [
                { metric: "Collection Rate", value: collectionRate, target: 90, percentage: collectionRate },
                { metric: "On-time Payment Rate", value: paymentRate, target: 90, percentage: paymentRate },
                { metric: "Avg Client Value", value: `₹${avgValue.toLocaleString("en-IN")}`, target: "₹1,00,000", percentage: Math.min(100, Math.round((avgValue / 100000) * 100)) },
                { metric: "Total Invoices", value: totalInvoices, target: 20, percentage: Math.min(100, Math.round((totalInvoices / 20) * 100)) },
            ];

            setData({
                kpis,
                revenueByCategory,
                monthlyTrends,
                clientMetrics,
                rawMetrics: { revenue, expenses, netProfit, collectionRate, totalClients, totalInvoices },
                aiContext: { openInvoices, overdueInvoices },
            });
        } catch (error) {
            console.error("Failed to load analytics:", error);
            toast.error("Failed to load analytics data");
            setData(FALLBACK_DATA);
        } finally {
            setLoading(false);
        }
    };

    // Fetch AI insights whenever the analytics data changes or the user retries.
    useEffect(() => {
        if (!data) return;
        const raw = data.rawMetrics || {};
        fetchAiInsights({
            revenue: Number(raw.revenue || 0),
            expenses: Number(raw.expenses || 0),
            netProfit: Number(raw.netProfit || 0),
            collectionRate: Number(raw.collectionRate || 0),
            totalClients: Number(raw.totalClients || 0),
            totalInvoices: Number(raw.totalInvoices || 0),
            openInvoices: data.aiContext?.openInvoices || [],
            overdueInvoices: data.aiContext?.overdueInvoices || [],
        });
    }, [data, aiAttempt]);

    const retryAiInsights = () => {
        setAiError("");
        setAiInsights([]);
        setAiAttempt((attempt) => attempt + 1);
    };

    const fetchAiInsights = async ({
        revenue,
        expenses,
        netProfit,
        collectionRate,
        totalClients,
        totalInvoices,
        openInvoices,
        overdueInvoices,
    }) => {
        setAiLoading(true);
        setAiError("");
        setAiInsights([]);
        try {
            const overdueTotal = overdueInvoices.reduce((sum, invoice) => sum + invoice.outstanding, 0);
            const invoiceLines = openInvoices.slice(0, 8).map((invoice) => {
                const dueLabel = invoice.dueDate ? formatDate(invoice.dueDate) : "No due date";
                return `${invoice.description}: ${formatInr(invoice.outstanding)}, due ${dueLabel}${invoice.isOverdue ? " (overdue)" : ""}`;
            });
            const prompt = `Analyze this business financial data (all-time totals) and provide 3-4 specific, actionable insights as JSON:
Revenue: ${formatInr(revenue)}
Expenses: ${formatInr(expenses)}
Net Profit: ${formatInr(netProfit)}
Collection Rate: ${collectionRate.toFixed(1)}%
Active Clients: ${totalClients}
Total Invoices: ${totalInvoices}
Overdue invoices: ${overdueInvoices.length}${overdueInvoices.length > 0 ? ` (${formatInr(overdueTotal)})` : ""}
Open invoices: ${invoiceLines.length > 0 ? invoiceLines.join("; ") : "None"}

Return JSON array: [{type: "warning|opportunity|success", title: "...", message: "...", action: "...", priority: "high|medium|low"}]`;

            const response = await api.post("/api/v1/agent/chat", {
                message: prompt,
                user_id: user.id,
                org_id: orgId,
                session_id: `dashboard-${Date.now()}`,
                context: { channel: "dashboard", agent_type: "finance" },
            });

            const payload = response?.data ?? response;
            const message = payload?.message;

            if (!message || !String(message).trim()) {
                setAiError("AI did not return any insights for this data.");
                return;
            }

            const rawMessage = String(message).trim();
            const jsonText = rawMessage
                .replace(/^```(?:json)?\s*/i, "")
                .replace(/\s*```$/, "")
                .trim();

            let parsed = null;
            try {
                parsed = JSON.parse(jsonText);
            } catch {
                parsed = null;
            }

            if (Array.isArray(parsed)) {
                if (parsed.length > 0) {
                    setAiInsights(parsed);
                } else {
                    setAiError("AI returned no actionable insights.");
                }
                return;
            }

            if (parsed && Array.isArray(parsed.insights)) {
                if (parsed.insights.length > 0) {
                    setAiInsights(parsed.insights);
                } else {
                    setAiError("AI returned no actionable insights.");
                }
                return;
            }

            setAiInsights([{ type: "opportunity", title: "AI Analysis", message: rawMessage, priority: "medium" }]);
        } catch (err) {
            console.error("AI insights fetch failed:", err);
            setAiError(err?.message ? `Could not load AI insights: ${err.message}` : "Could not load AI insights.");
        } finally {
            setAiLoading(false);
        }
    };

    if (loading) {
        return (
            <div className="flex items-center justify-center h-96">
                <Loader2 className="h-8 w-8 animate-spin text-[#4CBB17]" />
            </div>
        );
    }

    if (!data) {
        return (
            <div className="flex flex-col items-center justify-center h-96 gap-4">
                <p className="text-[#A0A0A0]">Failed to load analytics data</p>
                <button onClick={fetchAnalytics} className="mo-btn-primary flex items-center gap-2">
                    <RefreshCw className="h-4 w-4" /> Retry
                </button>
            </div>
        );
    }

    const { kpis, revenueByCategory, monthlyTrends, clientMetrics } = data;

    return (
        <div className="flex flex-col gap-6">
            <div className="flex items-center justify-between flex-wrap gap-4">
                <div>
                    <h1 className="mo-h1">Overview</h1>
                    <p className="mo-text-secondary mt-1">Performance metrics for {orgName}</p>
                </div>
                <div className="flex gap-2">
                    <button onClick={fetchAnalytics} className="mo-btn-secondary flex items-center gap-2">
                        <RefreshCw className="h-4 w-4" /> Refresh
                    </button>
                </div>
            </div>

            <div>
                <h2 className="mo-h2">Key Metrics</h2>
                <p className="mo-text-secondary text-sm">All-time totals across all invoices and transactions</p>
            </div>

            <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-4">
                {kpis.map((kpi, index) => (
                    <div key={index} className="mo-stat-card">
                        <div className="flex items-center justify-between mb-3">
                            <span className="text-sm text-[#A0A0A0] font-medium">{kpi.name}</span>
                            {kpi.trend === "up" ? (
                                <TrendingUp className="h-4 w-4 text-[#4CBB17]" />
                            ) : kpi.trend === "down" ? (
                                <TrendingDown className="h-4 w-4 text-[#CD1C18]" />
                            ) : (
                                <Info className="h-4 w-4 text-[#A0A0A0]" />
                            )}
                        </div>
                        <div className="text-2xl font-bold text-white">{kpi.value}</div>
                        <p className={`text-xs mt-1 font-medium ${kpi.trend === "up" ? "text-[#4CBB17]" : kpi.trend === "down" ? "text-[#CD1C18]" : "text-[#A0A0A0]"}`}>
                            {kpi.change}
                        </p>
                    </div>
                ))}
            </div>

            <div className="grid gap-6 md:grid-cols-2">
                <InteractiveTrendCard
                    title="Revenue"
                    subtitle="Last 3 months"
                    totalValue={monthlyTrends.reduce((sum, month) => sum + month.revenue, 0)}
                    newValue={monthlyTrends[monthlyTrends.length - 1]?.revenue ?? 0}
                    totalValueLabel="3 Month Revenue"
                    newValueLabel="Current Month"
                    chartData={monthlyTrends.map((month) => ({ month: month.month, value: month.revenue }))}
                    defaultBarColor="#2A2A2A"
                    barColor="#4CBB17"
                    adjacentBarColor="#4CBB1760"
                    formatValue={(value) => `₹${value.toLocaleString("en-IN")}`}
                    formatTooltip={(value) => `₹${value.toLocaleString("en-IN")}`}
                />

                <InteractiveTrendCard
                    title="Expenses"
                    subtitle="Last 3 months"
                    totalValue={monthlyTrends.reduce((sum, month) => sum + month.expenses, 0)}
                    newValue={monthlyTrends[monthlyTrends.length - 1]?.expenses ?? 0}
                    totalValueLabel="3 Month Expenses"
                    newValueLabel="Current Month"
                    chartData={monthlyTrends.map((month) => ({ month: month.month, value: month.expenses }))}
                    defaultBarColor="#2A2A2A"
                    barColor="#CD1C18"
                    adjacentBarColor="#CD1C1860"
                    formatValue={(value) => `₹${value.toLocaleString("en-IN")}`}
                    formatTooltip={(value) => `₹${value.toLocaleString("en-IN")}`}
                />
            </div>

            {revenueByCategory.length > 0 && (
                <InteractiveTrendCard
                    title="Expense by Category"
                    subtitle="Breakdown of spending"
                    totalValue={revenueByCategory.reduce((sum, category) => sum + category.amount, 0)}
                    newValue={Math.max(...revenueByCategory.map((category) => category.amount))}
                    totalValueLabel="Total Spend"
                    newValueLabel="Top Category"
                    chartData={revenueByCategory.map((category) => ({ month: category.category.slice(0, 4), value: category.amount }))}
                    defaultBarColor="#2A2A2A"
                    barColor="#4CBB17"
                    adjacentBarColor="#4CBB1760"
                    formatValue={(value) => `₹${value.toLocaleString("en-IN")}`}
                    formatTooltip={(value) => `₹${value.toLocaleString("en-IN")}`}
                />
            )}

            <div className="mo-card">
                <h2 className="mo-h2 mb-1">Client Performance Metrics</h2>
                <p className="mo-text-secondary mb-6">Track your client-related KPIs and targets</p>
                <div className="grid gap-6 md:grid-cols-2 lg:grid-cols-4">
                    {clientMetrics.map((metric, index) => (
                        <div key={index} className="space-y-3">
                            <div className="flex items-center justify-between">
                                <span className="text-sm font-medium text-white">{metric.metric}</span>
                                <Target className="h-4 w-4 text-[#A0A0A0]" />
                            </div>
                            <div className="space-y-1.5">
                                <div className="flex justify-between text-sm items-end">
                                    <span className="font-bold text-lg leading-none text-white">
                                        {metric.value}
                                        {metric.metric.includes("Rate") ? "%" : ""}
                                    </span>
                                    <span className="text-xs text-[#A0A0A0]">
                                        Target: {metric.target}
                                        {metric.metric.includes("Rate") ? "%" : ""}
                                    </span>
                                </div>
                                <div className="mo-progress-bg">
                                    <div
                                        className="h-full rounded-full transition-all duration-500"
                                        style={{
                                            width: `${Math.min(metric.percentage, 100)}%`,
                                            backgroundColor: metric.percentage >= 90 ? "#4CBB17" : metric.percentage >= 70 ? "#FFB300" : "#CD1C18",
                                        }}
                                    />
                                </div>
                                <div className="text-xs text-[#A0A0A0]">{Math.round(metric.percentage)}% of target achieved</div>
                            </div>
                        </div>
                    ))}
                </div>
            </div>

            {/* AI-Powered Insights Section */}
            <div className="mo-card">
                <div className="flex items-center justify-between mb-4">
                    <div>
                        <h2 className="mo-h2 mb-1">AI Insights & Recommendations</h2>
                        <p className="mo-text-secondary">Data-driven analysis from your financial data</p>
                    </div>
                    {aiLoading && (
                        <div className="flex items-center gap-2 text-sm text-[#A0A0A0]">
                            <RefreshCw className="h-4 w-4 animate-spin text-[#4CBB17]" />
                            <span>Analyzing...</span>
                        </div>
                    )}
                </div>
                {aiLoading ? (
                    <div className="p-4 bg-[#1A1A1A] border border-[#2A2A2A] rounded-xl text-center">
                        <RefreshCw className="h-8 w-8 animate-spin text-[#4CBB17] mx-auto mb-2" />
                        <p className="text-sm text-[#A0A0A0]">AI is analyzing your financial data...</p>
                    </div>
                ) : aiInsights.length > 0 ? (
                    <div className="space-y-3">
                        {aiInsights.map((insight, idx) => (
                            <div
                                key={idx}
                                className={`p-4 rounded-xl border-l-4 transition-all ${
                                    insight.type === "warning" ? "bg-[#CD1C1810] border-[#CD1C18]" :
                                    insight.type === "opportunity" ? "bg-[#FFB30010] border-[#FFB300]" :
                                    "bg-[#4CBB1710] border-[#4CBB17]"
                                }`}
                            >
                                <div className="flex items-start gap-3">
                                    <div className={`flex-shrink-0 p-2 rounded-lg ${
                                        insight.type === "warning" ? "bg-[#CD1C1820]" :
                                        insight.type === "opportunity" ? "bg-[#FFB30020]" :
                                        "bg-[#4CBB1720]"
                                    }`}>
                                        {insight.type === "warning" && <AlertTriangle className="h-5 w-5 text-[#CD1C18]" />}
                                        {insight.type === "opportunity" && <Lightbulb className="h-5 w-5 text-[#FFB300]" />}
                                        {insight.type === "success" && <Zap className="h-5 w-5 text-[#4CBB17]" />}
                                    </div>
                                    <div className="flex-1 min-w-0">
                                        <h4 className={`font-semibold text-sm ${insight.type === "warning" ? "text-[#CD1C18]" : insight.type === "opportunity" ? "text-[#FFB300]" : "text-[#4CBB17]"}`}>
                                            {insight.title}
                                            <span className={`ml-2 px-1.5 py-0.5 text-[10px] font-medium rounded ${insight.priority === "high" ? "bg-[#CD1C1820] text-[#CD1C18]" : insight.priority === "medium" ? "bg-[#FFB30020] text-[#FFB300]" : "bg-[#4CBB1720] text-[#4CBB17]"}`}>
                                                {insight.priority}
                                            </span>
                                        </h4>
                                        <p className="text-sm text-[#A0A0A0] mt-1">{insight.message}</p>
                                        {insight.action && (
                                            <button
                                                className="mt-2 text-xs text-[#4CBB17] hover:underline font-medium"
                                                onClick={() => {
                                                    if (insight.action === "invoices") window.location.href = "/invoices";
                                                    else if (insight.action === "clients") window.location.href = "/clients";
                                                    else if (insight.action === "cashflow") window.location.href = "/cashflow";
                                                    else if (insight.action === "transactions") window.location.href = "/transactions";
                                                    else if (insight.action === "compliance") window.location.href = "/compliance";
                                                }}
                                            >
                                                {insight.actionLabel || `Take action →`}
                                            </button>
                                        )}
                                    </div>
                                </div>
                            </div>
                        ))}
                    </div>
                ) : (
                    <div className="p-4 bg-[#1A1A1A] border border-[#2A2A2A] rounded-xl text-center">
                        <Lightbulb className="h-8 w-8 text-[#A0A0A0] mx-auto mb-2" />
                        <p className="text-sm text-[#A0A0A0]">{aiError || "No AI insights are available for this data yet."}</p>
                        <button onClick={retryAiInsights} className="mo-btn-secondary mt-3 inline-flex items-center gap-2">
                            <RefreshCw className="h-4 w-4" /> Retry analysis
                        </button>
                    </div>
                )}
            </div>
        </div>
    );
}
