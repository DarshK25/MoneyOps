import { useEffect, useState, useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { Loader2, RefreshCw, Download, TrendingUp, TrendingDown, DollarSign, FileText, Target, Activity, CheckCircle, AlertTriangle } from "lucide-react";
import {
    BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
    PieChart as RePieChart, Pie, Cell,
} from "recharts";
import { api } from "@/lib/api";
import { useUser } from "@/contexts/AuthContext";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import { InteractiveTrendCard } from "@/components/ui/trend-card";
import { formatDate } from "@/lib/utils";

const CHART_COLORS = ["#4CBB17", "#CD1C1880", "#60A5FA", "#FFB300", "#A78BFA", "#34D399"];

const PRIORITY_BADGE = {
    critical: "bg-[#CD1C1820] text-[#CD1C18] border-[#CD1C1840]",
    high: "bg-[#CD1C1820] text-[#CD1C18] border-[#CD1C1840]",
    medium: "bg-[#FFB30020] text-[#FFB300] border-[#FFB30040]",
    low: "bg-[#4CBB1720] text-[#4CBB17] border-[#4CBB1740]",
};

const BUDGET_STATUS_COLOR = {
    under: "#4CBB17",
    "on-track": "#60A5FA",
    over: "#CD1C18",
};

function unwrap(res) {
    return res?.data ?? res ?? null;
}

function formatInr(value) {
    return `₹${Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 0 })}`;
}

function StatCard({ label, value, sub, icon: Icon, iconColor, accent }) {
    return (
        <div className="mo-card">
            <div className="flex items-center justify-between mb-2">
                <p className="text-xs text-[#A0A0A0] font-medium uppercase tracking-wide">{label}</p>
                {Icon && <Icon className="h-4 w-4" style={{ color: iconColor || "#A0A0A0" }} />}
            </div>
            <p className="text-2xl font-bold" style={{ color: accent || "#ffffff" }}>{value}</p>
            {sub && <p className="text-xs text-[#A0A0A0] mt-1">{sub}</p>}
        </div>
    );
}

const CustomTooltip = ({ active, payload, label }) => {
    if (!active || !payload?.length) return null;
    return (
        <div className="rounded-xl px-3 py-2 text-sm shadow-lg" style={{ backgroundColor: "#1A1A1A", border: "1px solid #2A2A2A" }}>
            {label && <p className="text-[#A0A0A0] mb-1">{label}</p>}
            {payload.map((p, i) => (
                <p key={i} style={{ color: p.color || "#4CBB17" }}>{p.name}: {typeof p.value === "number" ? `₹${p.value.toLocaleString()}` : p.value}</p>
            ))}
        </div>
    );
};

export function FinanceIntelligenceDashboard({ businessId: initialBusinessId }) {
    const navigate = useNavigate();
    const { user } = useUser();
    const { orgId } = useOnboardingStatus();
    
    // Default businessId to 1 if not provided, same as Orchestrator
    const businessId = initialBusinessId || "1";
    
    const [loading, setLoading] = useState(true);
    const [refreshing, setRefreshing] = useState(false);
    const [activeTab, setActiveTab] = useState("insights");
    const [metrics, setMetrics] = useState(null);
    const [budgets, setBudgets] = useState([]);
    const [insights, setInsights] = useState([]);
    const [ledgerEntries, setLedgerEntries] = useState([]);

    const hasRealBudgets = useMemo(() => {
        return (budgets || []).some((b) => Number(b.budgeted || 0) > 0);
    }, [budgets]);

    useEffect(() => {
        if (businessId && user?.id) {
            fetchFinanceData();
            const interval = setInterval(fetchFinanceData, 300000); // 5 minutes refresh
            return () => clearInterval(interval);
        }
    }, [businessId, user?.id, orgId]);

    async function fetchFinanceData() {
        setRefreshing(true);
        try {
            const [metricsRes, budgetsRes, insightsRes, ledgerRes, complianceRes] = await Promise.all([
                api.get("/api/finance-intelligence/metrics", { businessId }).catch(() => null),
                api.get("/api/finance-intelligence/budget", { businessId }).catch(() => null),
                api.get("/api/finance-intelligence/insights", { businessId }).catch(() => null),
                api.get("/api/finance-intelligence/ledger", { businessId }).catch(() => null),
                api.get("/api/compliance/status", { businessId }).catch(() => null),
            ]);

            const metricsData = unwrap(metricsRes);
            const budgetData = unwrap(budgetsRes);
            const insightsData = unwrap(insightsRes);
            const ledgerData = unwrap(ledgerRes);
            const complianceData = unwrap(complianceRes);

            if (metricsData) {
                const totalRevenue = Number(metricsData.revenue || 0);
                const expenses = Number(metricsData.expenses || 0);
                const netProfit = Number(metricsData.netProfit || 0);
                const gstSummary = complianceData?.gstSummary || null;
                const tdsSummary = complianceData?.tdsSummary || null;

                setMetrics({
                    totalRevenue,
                    expenses,
                    netProfit,
                    netMargin: totalRevenue > 0 ? (netProfit / totalRevenue) * 100 : 0,
                    collectionRate: Number(metricsData.collectionRate || 0),
                    totalInvoices: Number(metricsData.totalInvoices || 0),
                    overdueCount: Number(metricsData.overdueCount || 0),
                    overdueAmount: Number(metricsData.overdueAmount || 0),
                    paidCount: Number(metricsData.paidCount || 0),
                    gstPayable: gstSummary ? Number(gstSummary.netGstPayable || 0) : null,
                    gstPeriod: gstSummary?.period || null,
                    tdsPayable: tdsSummary ? Number(tdsSummary.payable || 0) : null,
                });
            } else {
                setMetrics(null);
            }

            const budgetItems = Array.isArray(budgetData?.items)
                ? budgetData.items
                : Array.isArray(budgetData) ? budgetData : [];
            setBudgets(budgetItems.map(b => ({
                ...b,
                budgeted: Number(b.budgeted || 0),
                actual: Number(b.actual || 0),
                variance: Number(b.variance || 0),
                variancePercent: Number(b.budgeted) > 0 ? (Number(b.variance) / Number(b.budgeted)) * 100 : null,
                status: String(b.status || "").toLowerCase() === "no_budget"
                    ? "no-budget"
                    : (Number(b.actual) > Number(b.budgeted) ? "over" : "under")
            })));

            const insightItems = Array.isArray(insightsData?.insights)
                ? insightsData.insights
                : Array.isArray(insightsData) ? insightsData : [];
            setInsights(insightItems.map((ins, i) => ({
                id: String(i),
                type: ins.type || "alert",
                title: ins.title,
                message: ins.description,
                priority: (ins.severity || "medium").toLowerCase(),
                actionable: ins.actionable,
                action: ins.actionable ? "View Details" : null
            })));

            const ledgerItems = Array.isArray(ledgerData?.entries)
                ? ledgerData.entries
                : Array.isArray(ledgerData) ? ledgerData : [];
            setLedgerEntries(ledgerItems.map((e) => ({
                particular: e.description || e.category || "Transaction",
                date: e.date,
                debit: e.type === "EXPENSE" ? Number(e.amount || 0) : 0,
                credit: e.type === "INCOME" ? Number(e.amount || 0) : 0,
                balance: Number(e.balance || 0)
            })));
        } catch (error) {
            console.error("Failed to fetch finance data:", error);
            setMetrics(null);
        } finally {
            setLoading(false);
            setRefreshing(false);
        }
    }

    if (loading) {
        return (
            <div className="flex justify-center items-center h-64">
                <Loader2 className="h-8 w-8 animate-spin text-[#4CBB17]" />
            </div>
        );
    }

    const tabs = [
        { id: "insights", label: "AI Insights" },
        { id: "budget", label: "Budget Analysis" },
        { id: "profitability", label: "Profitability" },
        { id: "ledger", label: "Ledger" },
    ];

    const emptyMetrics = {
        totalRevenue: 0, expenses: 0, netProfit: 0, netMargin: 0,
        collectionRate: 0, totalInvoices: 0, overdueCount: 0, overdueAmount: 0,
        paidCount: 0, gstPayable: null, gstPeriod: null, tdsPayable: null,
    };
    const currentMetrics = metrics || emptyMetrics;
    const collectionRate = Number(currentMetrics.collectionRate || 0);
    const collectionColor = collectionRate >= 80 ? "#4CBB17" : collectionRate >= 50 ? "#FFB300" : "#CD1C18";

    return (
        <div className="flex flex-col gap-6">
            {/* Header */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div className="flex items-center gap-4">
                    <div className="rounded-xl p-3" style={{ backgroundColor: "#4CBB1720", border: "1px solid #4CBB1740" }}>
                        <Activity className="h-6 w-6 text-[#4CBB17]" />
                    </div>
                    <div>
                        <h1 className="mo-h1">Finance Intelligence Agent</h1>
                        <p className="mo-text-secondary mt-0.5">Comprehensive financial analysis, monitoring & optimization</p>
                    </div>
                </div>
                <button onClick={fetchFinanceData} disabled={refreshing} className="mo-btn-secondary flex items-center gap-2 text-sm disabled:opacity-40">
                    <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} /> Refresh
                </button>
            </div>

            {/* Collections */}
            <div className="mo-card" style={{ borderColor: `${collectionColor}30` }}>
                <div className="flex items-start justify-between mb-4">
                    <div>
                        <p className="text-xs text-[#A0A0A0] font-medium uppercase tracking-wide mb-2">Collection Rate</p>
                        <p className="text-5xl font-bold" style={{ color: collectionColor }}>{collectionRate.toFixed(1)}<span className="text-2xl text-[#A0A0A0] ml-1">%</span></p>
                        <span className={`inline-block mt-2 text-xs px-2.5 py-1 rounded-full border font-medium`} style={{ color: collectionColor, borderColor: `${collectionColor}40`, backgroundColor: `${collectionColor}15` }}>
                            {collectionRate >= 80 ? "Strong collections" : collectionRate >= 50 ? "Mixed collections" : "Needs attention"}
                        </span>
                    </div>
                    <Activity className="h-8 w-8 text-[#2A2A2A]" />
                </div>
                <div className="h-2 w-full rounded-full bg-[#2A2A2A]">
                    <div className="h-full rounded-full transition-all duration-500" style={{ width: `${Math.min(collectionRate, 100)}%`, backgroundColor: collectionColor }} />
                </div>
                <p className="text-xs text-[#A0A0A0] mt-3">{currentMetrics.paidCount || 0} of {currentMetrics.totalInvoices || 0} invoices marked paid · all time</p>
            </div>

            {/* Key Metrics */}
            <div className="grid gap-4 md:grid-cols-4">
                <StatCard label="Total Revenue" value={formatInr(currentMetrics.totalRevenue)} sub="All-time income" icon={DollarSign} iconColor="#A0A0A0" />
                <StatCard label="Net Income" value={formatInr(currentMetrics.netProfit)} sub="All-time income − expenses" accent={(currentMetrics.netProfit || 0) >= 0 ? "#4CBB17" : "#CD1C18"} icon={(currentMetrics.netProfit || 0) >= 0 ? TrendingUp : TrendingDown} iconColor={(currentMetrics.netProfit || 0) >= 0 ? "#4CBB17" : "#CD1C18"} />
                <StatCard label="GST Payable" value={currentMetrics.gstPayable != null ? formatInr(currentMetrics.gstPayable) : "Not available"} sub={currentMetrics.gstPeriod ? `Period ${currentMetrics.gstPeriod}` : "From compliance status"} icon={FileText} iconColor="#A0A0A0" />
                <StatCard label="Net Profit Margin" value={`${(currentMetrics.netMargin || 0).toFixed(1)}%`} sub="All time" icon={Target} iconColor="#A0A0A0" />
            </div>

            {/* Tabs */}
            <div className="mo-card !p-0">
                <div className="flex border-b border-[#2A2A2A] px-4 overflow-x-auto">
                    {tabs.map(t => (
                        <button
                            key={t.id}
                            onClick={() => setActiveTab(t.id)}
                            className={`px-4 py-3.5 text-sm font-medium border-b-2 transition-colors whitespace-nowrap ${activeTab === t.id ? "border-[#4CBB17] text-[#4CBB17]" : "border-transparent text-[#A0A0A0] hover:text-white"}`}
                        >
                            {t.label}
                        </button>
                    ))}
                </div>
                <div className="p-5">

                    {/* AI Insights */}
                    {activeTab === "insights" && (
                        <div className="flex flex-col gap-3">
                            <p className="text-xs text-[#A0A0A0] mb-1">Generated from live invoice and transaction data</p>
                            {insights.length === 0 ? (
                                <div className="flex flex-col items-center py-16 text-center">
                                    <CheckCircle className="h-10 w-10 text-[#4CBB17] mb-3" />
                                    <p className="text-[#A0A0A0] text-sm">No insights at the moment. Insights appear once there is invoice or transaction activity.</p>
                                </div>
                            ) : insights.map(insight => (
                                <div key={insight.id} className="p-4 rounded-xl border transition-all" style={{
                                    backgroundColor: insight.priority === "high" || insight.priority === "critical" ? "#CD1C1810" : insight.priority === "medium" ? "#FFB30010" : "#4CBB1710",
                                    borderColor: insight.priority === "high" || insight.priority === "critical" ? "#CD1C1840" : insight.priority === "medium" ? "#FFB30040" : "#4CBB1740",
                                }}>
                                    <div className="flex items-start gap-3">
                                        {(insight.priority === "high" || insight.priority === "critical") && <AlertTriangle className="h-4 w-4 text-[#CD1C18] mt-0.5 flex-shrink-0" />}
                                        <div className="flex-1">
                                            <div className="flex items-center gap-2 mb-1 flex-wrap">
                                                <span className={`text-xs px-2 py-0.5 rounded-md font-medium border ${PRIORITY_BADGE[insight.priority] || PRIORITY_BADGE.low}`}>{insight.priority}</span>
                                                <span className="font-semibold text-white text-sm">{insight.title}</span>
                                            </div>
                                            <p className="text-sm text-[#A0A0A0]">{insight.message}</p>
                                            {insight.actionable && insight.action && (
                                                <button
                                                    className="mt-2 text-xs text-[#4CBB17] hover:underline font-medium"
                                                    onClick={() => {
                                                        const title = (insight.title || "").toLowerCase();
                                                        if (title.includes("collection") || title.includes("capital") || title.includes("overdue")) {
                                                            navigate("/invoices");
                                                        } else if (title.includes("expense") || title.includes("cost") || title.includes("spend")) {
                                                            navigate("/transactions");
                                                        } else if (title.includes("budget") || title.includes("baseline")) {
                                                            navigate("/settings");
                                                        } else if (title.includes("tax") || title.includes("gst") || title.includes("compliance")) {
                                                            navigate("/compliance");
                                                        } else {
                                                            navigate("/dashboard");
                                                        }
                                                    }}
                                                >{insight.action} →</button>
                                            )}
                                        </div>
                                    </div>
                                </div>
                            ))}
                        </div>
                    )}

                    {/* Budget Analysis */}
                    {activeTab === "budget" && (
                        <div className="flex flex-col gap-5">
                            <p className="text-xs text-[#A0A0A0]">Actual expense by category from stored transactions</p>
                            {!hasRealBudgets && budgets.length > 0 && (
                                <div className="rounded-xl border border-[#FFB30040] bg-[#FFB30010] p-4">
                                    <div className="flex items-start gap-3">
                                        <AlertTriangle className="h-4 w-4 text-[#FFB300] mt-0.5 flex-shrink-0" />
                                        <div>
                                            <p className="text-sm font-semibold text-white">No budget caps are configured</p>
                                            <p className="text-sm text-[#A0A0A0] mt-1">
                                                Showing real spend by category. Budget caps are not available from this view.
                                            </p>
                                        </div>
                                    </div>
                                </div>
                            )}
                            {budgets.length === 0 && (
                                <div className="rounded-xl border border-dashed border-[#2A2A2A] p-6 text-sm text-[#A0A0A0] text-center">
                                    No expense categories were returned for this workspace yet.
                                </div>
                            )}
                            {budgets.map(budget => (
                                <div key={budget.category} className="flex items-center gap-2">
                                    <div className="flex-1">
                                        <div className="flex items-center justify-between mb-1.5">
                                            <span className="font-medium text-white text-sm">{budget.category}</span>
                                            <span className="text-sm font-semibold" style={{ color: budget.status === "no-budget" ? "#FFB300" : (BUDGET_STATUS_COLOR[budget.status] || "#A0A0A0") }}>
                                                {budget.status === "no-budget"
                                                    ? "No budget set"
                                                    : `${budget.variancePercent > 0 ? "+" : ""}${budget.variancePercent?.toFixed(1) || 0}%`}
                                            </span>
                                        </div>
                                        <div className="flex items-center gap-3">
                                            <div className="flex-1 h-2 rounded-full bg-[#2A2A2A]">
                                                <div
                                                    className="h-full rounded-full transition-all"
                                                    style={{
                                                        width: `${budget.status === "no-budget" ? 100 : Math.min((budget.actual / Math.max(budget.budgeted, 1)) * 100, 100)}%`,
                                                        backgroundColor: budget.status === "no-budget" ? "#FFB300" : (BUDGET_STATUS_COLOR[budget.status] || "#A0A0A0")
                                                    }}
                                                />
                                            </div>
                                            <span className="text-xs text-[#A0A0A0] whitespace-nowrap">
                                                {budget.status === "no-budget"
                                                    ? `₹${Number(budget.actual || 0).toLocaleString()} actual`
                                                    : `₹${Number(budget.actual || 0).toLocaleString()} / ₹${Number(budget.budgeted || 0).toLocaleString()}`}
                                            </span>
                                        </div>
                                    </div>
                                </div>
                            ))}
                            {budgets.length > 0 && (
                                <div className="grid gap-4 md:grid-cols-2 mt-2">
                                    <InteractiveTrendCard
                                        title={hasRealBudgets ? "Budgeted" : "Budget Status"}
                                        subtitle={hasRealBudgets ? "By category" : "No budgets configured"}
                                        totalValue={budgets.reduce((s, b) => s + Number(b.budgeted || 0), 0)}
                                        newValue={Math.max(...budgets.map(b => Number(b.budgeted || 0)), 0)}
                                        totalValueLabel="Total Budget"
                                        newValueLabel="Highest"
                                        chartData={budgets.map(b => ({ month: b.category.slice(0, 3), value: hasRealBudgets ? Number(b.budgeted || 0) : 0 }))}
                                        defaultBarColor="#2A2A2A"
                                        barColor="#60A5FA"
                                        adjacentBarColor="#60A5FA60"
                                        formatValue={(v) => `₹${v.toLocaleString()}`}
                                        formatTooltip={(v) => `₹${v.toLocaleString()}`}
                                    />
                                    <InteractiveTrendCard
                                        title="Actual Spend"
                                        subtitle="By category"
                                        totalValue={budgets.reduce((s, b) => s + Number(b.actual || 0), 0)}
                                        newValue={Math.max(...budgets.map(b => Number(b.actual || 0)), 0)}
                                        totalValueLabel="Total Actual"
                                        newValueLabel="Highest"
                                        chartData={budgets.map(b => ({ month: b.category.slice(0, 3), value: Number(b.actual || 0) }))}
                                        defaultBarColor="#2A2A2A"
                                        barColor="#4CBB17"
                                        adjacentBarColor="#4CBB1760"
                                        formatValue={(v) => `₹${v.toLocaleString()}`}
                                        formatTooltip={(v) => `₹${v.toLocaleString()}`}
                                    />
                                </div>
                            )}
                        </div>
                    )}

                    {/* Profitability */}
                    {activeTab === "profitability" && (
                        <div className="flex flex-col gap-5">
                            <div className="grid gap-5 md:grid-cols-2">
                                <div>
                                    <h3 className="font-semibold text-white mb-4">Income &amp; Expense Summary</h3>
                                    <div className="flex flex-col gap-3 text-sm">
                                        <div className="flex justify-between py-2 border-b border-[#2A2A2A]">
                                            <span className="text-[#A0A0A0]">Total Income</span>
                                            <span className="font-bold text-[#4CBB17]">{formatInr(currentMetrics.totalRevenue)}</span>
                                        </div>
                                        <div className="flex justify-between py-2 border-b border-[#2A2A2A]">
                                            <span className="text-[#A0A0A0]">Total Expenses</span>
                                            <span className="font-semibold text-white">{formatInr(currentMetrics.expenses)}</span>
                                        </div>
                                        <div className="flex justify-between py-2 border-b border-[#2A2A2A]">
                                            <span className="text-[#A0A0A0]">Net Profit</span>
                                            <span className="font-bold text-[#60A5FA]">{formatInr(currentMetrics.netProfit)}</span>
                                        </div>
                                        <div className="flex justify-between py-2">
                                            <span className="text-[#A0A0A0]">Net Margin</span>
                                            <span className="font-semibold text-white">{(currentMetrics.netMargin || 0).toFixed(1)}%</span>
                                        </div>
                                    </div>
                                </div>
                                <div>
                                    <h3 className="font-semibold text-white mb-4">Income vs Expenses</h3>
                                    {(currentMetrics.totalRevenue || currentMetrics.expenses) ? (
                                        <ResponsiveContainer width="100%" height={200}>
                                            <RePieChart>
                                                <Pie data={[{ name: "Income", value: Number(currentMetrics.totalRevenue || 0) }, { name: "Expenses", value: Number(currentMetrics.expenses || 0) }]}
                                                    cx="50%" cy="50%" labelLine={false} outerRadius={80} dataKey="value">
                                                    {[0, 1].map((_, index) => <Cell key={`cell-${index}`} fill={CHART_COLORS[index]} />)}
                                                </Pie>
                                                <Tooltip content={<CustomTooltip />} />
                                            </RePieChart>
                                        </ResponsiveContainer>
                                    ) : (
                                        <div className="flex items-center justify-center h-[200px] text-sm text-[#A0A0A0]">No income or expense data yet.</div>
                                    )}
                                </div>
                            </div>
                            <InteractiveTrendCard
                                title="Income vs Expenses"
                                subtitle="All-time totals"
                                totalValue={Number(currentMetrics.totalRevenue || 0)}
                                newValue={Number(currentMetrics.netProfit || 0)}
                                totalValueLabel="Total Income"
                                newValueLabel="Net Profit"
                                chartData={[
                                    { month: "Income", value: Number(currentMetrics.totalRevenue || 0) },
                                    { month: "Expenses", value: Number(currentMetrics.expenses || 0) },
                                    { month: "Net", value: Number(currentMetrics.netProfit || 0) },
                                ]}
                                defaultBarColor="#2A2A2A"
                                barColor="#4CBB17"
                                adjacentBarColor="#4CBB1760"
                                formatValue={(v) => `₹${Number(v).toLocaleString()}`}
                                formatTooltip={(v) => `₹${Number(v).toLocaleString()}`}
                            />
                        </div>
                    )}

                    {/* Ledger */}
                    {activeTab === "ledger" && (
                        <div>
                            <div className="flex justify-between items-center mb-4">
                                <div>
                                    <h3 className="font-semibold text-white">General Ledger</h3>
                                    <p className="text-xs text-[#A0A0A0] mt-0.5">Latest transaction entries (all time)</p>
                                </div>
                                <button className="mo-btn-secondary flex items-center gap-2 text-sm">
                                    <Download className="h-4 w-4" /> Export
                                </button>
                            </div>
                            <div className="rounded-xl overflow-hidden border border-[#2A2A2A]">
                                <table className="w-full text-sm">
                                    <thead className="bg-[#1A1A1A]">
                                        <tr>
                                            {["Particular", "Date", "Debit", "Credit", "Balance"].map((h, i) => (
                                                <th key={h} className={`p-3 text-xs font-medium text-[#A0A0A0] uppercase ${i === 0 ? "text-left" : "text-right"}`}>{h}</th>
                                            ))}
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-[#2A2A2A]">
                                        {ledgerEntries.length === 0 && (
                                            <tr>
                                                <td colSpan={5} className="p-6 text-center text-[#A0A0A0]">No ledger entries yet.</td>
                                            </tr>
                                        )}
                                        {ledgerEntries.slice(0, 20).map((entry, idx) => (
                                            <tr key={idx} className="hover:bg-[#1A1A1A] transition-colors">
                                                <td className="p-3 text-white font-medium">{entry.particular}</td>
                                                <td className="p-3 text-right text-[#A0A0A0]">{formatDate(entry.date)}</td>
                                                <td className="p-3 text-right text-[#CD1C18]">{entry.debit > 0 ? `₹${entry.debit.toLocaleString()}` : "—"}</td>
                                                <td className="p-3 text-right text-[#4CBB17]">{entry.credit > 0 ? `₹${entry.credit.toLocaleString()}` : "—"}</td>
                                                <td className="p-3 text-right font-semibold text-white">₹{entry.balance.toLocaleString()}</td>
                                            </tr>
                                        ))}
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    )}

                </div>
            </div>
        </div>
    );
}
