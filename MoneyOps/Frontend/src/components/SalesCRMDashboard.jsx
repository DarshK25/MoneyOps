import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { RefreshCw, TrendingUp, TrendingDown, AlertTriangle, Users, DollarSign, Activity, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { useUser } from "@/contexts/AuthContext";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";

const PRIORITY_BADGE = {
    high: "bg-[#CD1C1820] text-[#CD1C18] border-[#CD1C1840]",
    medium: "bg-[#FFB30020] text-[#FFB300] border-[#FFB30040]",
    low: "bg-[#4CBB1720] text-[#4CBB17] border-[#4CBB1740]",
};

function StatCard({ label, value, sub, icon: Icon, iconColor }) {
    return (
        <div className="mo-card">
            <div className="flex items-center justify-between mb-2">
                <p className="text-xs text-[#A0A0A0] font-medium uppercase tracking-wide">{label}</p>
                {Icon && <Icon className="h-4 w-4" style={{ color: iconColor || "#A0A0A0" }} />}
            </div>
            <p className="text-2xl font-bold text-white">{value}</p>
            {sub && <p className="text-xs text-[#A0A0A0] mt-1">{sub}</p>}
        </div>
    );
}

function unwrap(res) {
    return res?.data ?? res ?? null;
}

function toArrayPage(res) {
    const payload = unwrap(res);
    if (Array.isArray(payload)) return { items: payload, totalElements: payload.length };
    const items = Array.isArray(payload?.content) ? payload.content : [];
    const totalElements = Number(payload?.totalElements ?? items.length);
    return { items, totalElements: Number.isFinite(totalElements) ? totalElements : items.length };
}

const CLIENT_STATUSES = ["ACTIVE", "INACTIVE", "SUSPENDED"];

export function SalesCRMDashboard({ businessId, onRefresh }) {
    const navigate = useNavigate();
    const { user } = useUser();
    const { orgId } = useOnboardingStatus();
    const [loading, setLoading] = useState(true);
    const [clients, setClients] = useState([]);
    const [clientTotal, setClientTotal] = useState(0);
    const [inactiveTotal, setInactiveTotal] = useState(0);
    const [invoices, setInvoices] = useState([]);
    const [metricsData, setMetricsData] = useState(null);
    const [revenueSummary, setRevenueSummary] = useState(null);

    useEffect(() => {
        if (user?.id) {
            fetchCRMData();
        }
    }, [businessId, user?.id, orgId]);

    async function fetchCRMData() {
        setLoading(true);
        try {
            const [clientPages, invoicesRes, metricsRes, revenueRes] = await Promise.all([
                // Query each status explicitly so we never silently drop inactive/suspended clients.
                Promise.all(CLIENT_STATUSES.map(status =>
                    api.get("/api/clients", { status, size: 1000 }).catch(() => null)
                )),
                api.get("/api/invoices", { size: 1000 }).catch(() => null),
                api.get("/api/finance-intelligence/metrics", { businessId }).catch(() => null),
                api.get("/api/finance-intelligence/client-revenue-summary", { businessId, limit: 1000 }).catch(() => null),
            ]);

            const merged = new Map();
            let serverTotal = 0;
            let inactiveServerTotal = 0;
            clientPages.forEach((res, index) => {
                const page = toArrayPage(res);
                page.items.forEach((client) => {
                    const key = client.id ?? client.email ?? `${index}-${merged.size}`;
                    if (!merged.has(key)) merged.set(key, client);
                });
                if (page.totalElements > 0) serverTotal += page.totalElements;
                if (CLIENT_STATUSES[index] !== "ACTIVE") inactiveServerTotal += page.totalElements;
            });

            const mergedClients = Array.from(merged.values());
            setClients(mergedClients);
            setClientTotal(serverTotal || mergedClients.length);
            setInactiveTotal(inactiveServerTotal);
            setInvoices(toArrayPage(invoicesRes).items);
            setMetricsData(unwrap(metricsRes));
            setRevenueSummary(unwrap(revenueRes));
        } catch (error) {
            console.error("Failed to fetch CRM data:", error);
        } finally {
            setLoading(false);
        }
    }

    if (loading) {
        return (
            <div className="flex items-center justify-center h-64">
                <Loader2 className="h-8 w-8 animate-spin text-[#4CBB17]" />
            </div>
        );
    }

    // Client counts come from the server page total; active/inactive are derived from the full list.
    const totalClients = clientTotal || clients.length;
    const activeClients = clients.filter(c => String(c.status || "").toUpperCase() === "ACTIVE").length;
    const inactiveClients = inactiveTotal > 0
        ? inactiveTotal
        : clients.filter(c => String(c.status || "").toUpperCase() !== "ACTIVE").length;

    const collectionRate = Number(metricsData?.collectionRate || 0);
    const paidCount = Number(metricsData?.paidCount || 0);
    const totalInvoices = Number(metricsData?.totalInvoices ?? invoices.length);
    const paymentRate = totalInvoices > 0 ? Math.round((paidCount / totalInvoices) * 100) : 0;
    const healthScore = totalInvoices > 0 ? Math.min(100, Math.round((collectionRate + paymentRate) / 2)) : 0;

    // Per-client revenue: prefer the server-side revenue summary; fall back to invoice aggregation.
    const revenueById = new Map();
    (revenueSummary?.topClients || []).forEach((item) => {
        if (item?.clientId != null) revenueById.set(String(item.clientId), item);
    });

    const invoiceAgg = {};
    invoices.forEach((inv) => {
        const key = inv.clientId != null ? String(inv.clientId) : "";
        if (!key) return;
        if (!invoiceAgg[key]) invoiceAgg[key] = { count: 0, billed: 0, collected: 0, outstanding: 0 };
        const total = Number(inv.totalAmount || 0);
        const paid = Number(inv.amountPaid ?? (String(inv.status || "").toUpperCase() === "PAID" ? total : 0));
        const balance = Number(inv.balanceDue ?? Math.max(total - paid, 0));
        invoiceAgg[key].count += 1;
        invoiceAgg[key].billed += total;
        invoiceAgg[key].collected += paid;
        invoiceAgg[key].outstanding += balance;
    });

    const enrichedClients = clients.map(c => {
        const rev = revenueById.get(String(c.id));
        const agg = invoiceAgg[String(c.id)] || { count: 0, billed: 0, collected: 0, outstanding: 0 };
        const revHasData = rev && (
            Number(rev.billedRevenue || 0) > 0
            || Number(rev.collectedRevenue || 0) > 0
            || Number(rev.invoiceCount || 0) > 0
        );
        const source = revHasData ? {
            invoiceCount: Number(rev.invoiceCount || 0),
            billed: Number(rev.billedRevenue || 0),
            collected: Number(rev.collectedRevenue || 0),
            outstanding: Number(rev.outstandingRevenue || 0),
        } : agg;
        return {
            name: c.name || c.company || "Unknown",
            invoiceCount: source.invoiceCount,
            billedRevenue: source.billed,
            collectedRevenue: source.collected,
            outstandingRevenue: source.outstanding,
            trend: source.collected > 0 ? "up" : "down",
            status: c.status,
            email: c.email,
        };
    }).sort((a, b) => b.billedRevenue - a.billedRevenue);

    const invoiceBilled = invoices.reduce((sum, inv) => sum + Number(inv.totalAmount || 0), 0);
    const invoiceCollected = invoices.reduce((sum, inv) => sum + Number(inv.amountPaid || 0), 0);
    const summaryBilled = Number(revenueSummary?.totalBilledRevenue ?? 0);
    const summaryCollected = Number(revenueSummary?.totalCollectedRevenue ?? 0);
    // Fall back to invoice totals when the summary returns zero (e.g. invoices without a clientId).
    const totalBilled = summaryBilled > 0 ? summaryBilled : invoiceBilled;
    const totalCollected = summaryCollected > 0 ? summaryCollected : invoiceCollected;

    // Overdue must match the rest of the app: prefer the metrics endpoint, fall back to OVERDUE invoices.
    const overdueInvoices = invoices.filter(inv => String(inv.status || "").toUpperCase() === "OVERDUE");
    const overdueCount = Number(metricsData?.overdueCount ?? overdueInvoices.length);
    const overdueAmount = Number(metricsData?.overdueAmount
        ?? overdueInvoices.reduce((sum, inv) => sum + Number(inv.totalAmount ?? inv.balanceDue ?? 0), 0));

    // Build insights from real data
    const insights = [];
    if (overdueCount > 0) {
        insights.push({
            priority: "high", title: "Overdue Invoices Alert",
            message: `${overdueCount} invoice${overdueCount === 1 ? "" : "s"} totalling ₹${overdueAmount.toLocaleString("en-IN")} are overdue. Follow up immediately.`,
            action: "Review Invoices"
        });
    }
    if (inactiveClients > 0) {
        insights.push({
            priority: "medium", title: "Inactive Clients",
            message: `${inactiveClients} client${inactiveClients === 1 ? "" : "s"} are currently inactive. Consider re-engagement campaigns.`,
            action: "View Clients"
        });
    }
    if (totalInvoices > 0 && collectionRate < 50) {
        insights.push({
            priority: "high", title: "Low Collection Rate",
            message: `Only ${collectionRate.toFixed(1)}% of invoices are being collected on time. This needs attention.`,
            action: "Set Reminders"
        });
    }
    if (enrichedClients.length > 0 && enrichedClients[0].billedRevenue > 0) {
        insights.push({
            priority: "low", title: "Top Client",
            message: `${enrichedClients[0].name} is your highest billed client with ₹${enrichedClients[0].billedRevenue.toLocaleString("en-IN")} invoiced.`,
            action: "View Details"
        });
    }

    return (
        <div className="flex flex-col gap-6">
            {/* Header */}
            <div className="flex items-center justify-between flex-wrap gap-3">
                <div className="flex items-center gap-4">
                    <div className="rounded-xl p-3" style={{ backgroundColor: "#4CBB1720", border: "1px solid #4CBB1740" }}>
                        <Users className="h-6 w-6 text-[#4CBB17]" />
                    </div>
                    <div>
                        <h1 className="mo-h1">Clients &amp; Receivables</h1>
                        <p className="mo-text-secondary mt-0.5">Revenue &amp; client intelligence from live invoices and payments</p>
                    </div>
                </div>
                <button onClick={() => { fetchCRMData(); onRefresh?.(); }} className="mo-btn-secondary flex items-center gap-2 text-sm">
                    <RefreshCw className="h-4 w-4" /> Refresh
                </button>
            </div>

            {/* Key Metrics */}
            <div className="grid gap-4 md:grid-cols-4">
                <StatCard label="Total Clients" value={totalClients} sub="All statuses" icon={Users} iconColor="#A0A0A0" />
                <StatCard label="Active Clients" value={activeClients} sub={`${inactiveClients} inactive`} icon={Activity} iconColor="#4CBB17" />
                <StatCard label="Overdue Invoices" value={overdueCount} sub={`₹${overdueAmount.toLocaleString("en-IN")} outstanding`} icon={AlertTriangle} iconColor="#CD1C18" />
                <StatCard label="Collected Revenue" value={`₹${totalCollected.toLocaleString("en-IN")}`} sub={`₹${totalBilled.toLocaleString("en-IN")} billed`} icon={DollarSign} iconColor="#FFB300" />
            </div>

            {/* Client Health */}
            <div className="mo-card">
                <h2 className="mo-h2 mb-4">Client Relationship Health</h2>
                <div className="flex items-center justify-between mb-3">
                    <span className="text-sm text-[#A0A0A0]">Overall Health Score</span>
                    <span className="text-2xl font-bold text-[#4CBB17]">{healthScore}/100</span>
                </div>
                <div className="h-2 w-full rounded-full bg-[#2A2A2A] mb-2">
                    <div className="h-full rounded-full transition-all" style={{ width: `${healthScore}%`, backgroundColor: "#4CBB17" }} />
                </div>
                <p className="text-xs text-[#A0A0A0] mb-5">Derived from collection and payment rates</p>
                <div className="grid grid-cols-3 gap-4 text-sm">
                    {[
                        { label: "Payment Reliability", value: `${paymentRate}%` },
                        { label: "Collection Rate", value: `${collectionRate.toFixed(0)}%` },
                        { label: "Retention Rate", value: `${totalClients > 0 ? Math.round((activeClients / totalClients) * 100) : 0}%` },
                    ].map(({ label, value }) => (
                        <div key={label}>
                            <p className="text-xs text-[#A0A0A0] mb-1">{label}</p>
                            <p className="font-semibold text-white">{value}</p>
                        </div>
                    ))}
                </div>
            </div>

            {/* Top Clients */}
            <div className="mo-card">
                <h2 className="mo-h2 mb-4">Top Clients by Revenue</h2>
                <div className="flex flex-col gap-3">
                    {enrichedClients.length === 0 && (
                        <p className="text-[#A0A0A0] text-sm text-center py-8">No client data available yet</p>
                    )}
                    {enrichedClients.slice(0, 5).map((client, i) => (
                        <div key={i} className="flex items-center justify-between p-3 rounded-xl border border-[#2A2A2A] hover:border-[#3A3A3A] transition-all">
                            <div className="flex items-center gap-3">
                                <div className="w-8 h-8 rounded-full flex items-center justify-center text-sm font-bold text-black flex-shrink-0" style={{ backgroundColor: "#4CBB17" }}>
                                    {i + 1}
                                </div>
                                <div>
                                    <p className="font-semibold text-white text-sm">{client.name}</p>
                                    <p className="text-xs text-[#A0A0A0]">
                                        {client.invoiceCount} invoices · ₹{client.collectedRevenue.toLocaleString("en-IN")} collected
                                        {client.outstandingRevenue > 0 ? ` · ₹${client.outstandingRevenue.toLocaleString("en-IN")} outstanding` : (client.email || "")}
                                    </p>
                                </div>
                            </div>
                            <div className="text-right">
                                <p className="font-semibold text-white text-sm">₹{client.billedRevenue.toLocaleString("en-IN")} billed</p>
                                <div className={`text-xs flex items-center justify-end gap-1 ${client.trend === "up" ? "text-[#4CBB17]" : "text-[#CD1C18]"}`}>
                                    {client.trend === "up"
                                        ? <TrendingUp className="h-3 w-3" />
                                        : <TrendingDown className="h-3 w-3" />}
                                    {client.status}
                                </div>
                            </div>
                        </div>
                    ))}
                </div>
            </div>

            {/* AI Insights */}
            <div className="mo-card">
                <h2 className="mo-h2 mb-1">AI Insights & Recommendations</h2>
                <p className="mo-text-secondary mb-4">Insights generated from your live data</p>
                <div className="flex flex-col gap-3">
                    {insights.length === 0 && (
                        <p className="text-[#A0A0A0] text-sm text-center py-8">No actionable insights at the moment</p>
                    )}
                    {insights.map((insight, i) => (
                        <div key={i} className="p-4 rounded-xl border transition-all" style={{
                            backgroundColor: insight.priority === "high" ? "#CD1C1810" : insight.priority === "medium" ? "#FFB30010" : "#4CBB1710",
                            borderColor: insight.priority === "high" ? "#CD1C1840" : insight.priority === "medium" ? "#FFB30040" : "#4CBB1740",
                        }}>
                            <div className="flex items-start gap-3">
                                {insight.priority === "high" && <AlertTriangle className="h-4 w-4 text-[#CD1C18] mt-0.5 flex-shrink-0" />}
                                <div className="flex-1">
                                    <div className="flex items-center gap-2 mb-1 flex-wrap">
                                        <span className={`text-xs px-2 py-0.5 rounded-md font-medium border ${PRIORITY_BADGE[insight.priority]}`}>{insight.priority}</span>
                                        <span className="font-semibold text-white text-sm">{insight.title}</span>
                                    </div>
                                    <p className="text-sm text-[#A0A0A0]">{insight.message}</p>
                                    {insight.action && (
                                        <button className="mt-2 text-xs text-[#4CBB17] hover:underline font-medium" onClick={() => {
                                            if (insight.action === "Review Invoices") navigate("/invoices");
                                            else if (insight.action === "View Clients") navigate("/clients");
                                            else if (insight.action === "Set Reminders") navigate("/invoices");
                                            else if (insight.action === "View Details") navigate("/clients");
                                        }}>{insight.action} →</button>
                                    )}
                                </div>
                            </div>
                        </div>
                    ))}
                </div>
            </div>
        </div>
    );
}
