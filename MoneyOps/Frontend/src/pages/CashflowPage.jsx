import { useEffect, useMemo, useState } from "react";
import { TrendingUp, TrendingDown, AlertTriangle, Calendar, Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { parseAppDate } from "@/lib/dateTime";
import { formatDate } from "@/lib/utils";
import { useUser } from "@/contexts/AuthContext";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";

const FORECAST_WINDOWS = [7, 30, 90];

const PRIORITY_BADGE = {
    high: "bg-[#CD1C1820] text-[#CD1C18] border-[#CD1C1840]",
    medium: "bg-[#FFB30020] text-[#FFB300] border-[#FFB30040]",
    low: "bg-[#A0A0A020] text-[#A0A0A0] border-[#A0A0A040]",
};

function formatInr(value) {
    return `₹${Number(value || 0).toLocaleString("en-IN")}`;
}

function daysUntil(value) {
    const target = parseAppDate(value);
    if (!target) return null;
    const now = new Date();
    const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const startTarget = new Date(target.getFullYear(), target.getMonth(), target.getDate());
    return Math.round((startTarget - startToday) / 86400000);
}

function dueDateLabel(value) {
    const parsed = parseAppDate(value);
    return parsed ? formatDate(parsed) : "No due date";
}

function compareDueDates(a, b) {
    if (a.delta === null && b.delta === null) return 0;
    if (a.delta === null) return 1;
    if (b.delta === null) return -1;
    return a.delta - b.delta;
}

export default function CashflowPage() {
    const { user } = useUser();
    const { orgId } = useOnboardingStatus();
    const [loading, setLoading] = useState(true);
    const [cashFlowData, setCashFlowData] = useState({
        invoices: [],
        transactions: [],
        metrics: {},
        backendForecast: [],
    });

    useEffect(() => {
        if (user?.id && orgId) {
            fetchCashFlow();
        }
    }, [user?.id, orgId]);

    async function fetchCashFlow() {
        setLoading(true);
        try {
            const [invoicesData, transactionsData, metricsData, forecastResponse] = await Promise.all([
                api.get("/api/invoices").catch(() => ({ content: [], data: [] })),
                api.get("/api/transactions").catch(() => ({ content: [], transactions: [] })),
                api.get("/api/finance-intelligence/metrics", { businessId: 1 }).catch(() => ({})),
                api.get("/api/cashflow/forecast", { months: 3 }).catch(() => null),
            ]);

            const forecastPayload = forecastResponse?.data ?? forecastResponse;

            setCashFlowData({
                invoices: Array.isArray(invoicesData) ? invoicesData : invoicesData?.data?.content || invoicesData?.content || invoicesData?.data || [],
                transactions: Array.isArray(transactionsData) ? transactionsData : transactionsData?.data?.content || transactionsData?.content || transactionsData?.transactions || [],
                metrics: metricsData?.data || metricsData || {},
                backendForecast: Array.isArray(forecastPayload?.forecast) ? forecastPayload.forecast : [],
            });
        } finally {
            setLoading(false);
        }
    }

    const {
        forecastData,
        monthlyForecast,
        upcomingPayments,
        expectedIncome,
        insights,
        hasFutureInvoices,
        hasScheduledExpenses,
    } = useMemo(() => {
        const invoices = cashFlowData.invoices || [];
        const transactions = cashFlowData.transactions || [];
        const metrics = cashFlowData.metrics || {};

        const openInvoices = invoices
            .filter((invoice) => !["PAID", "CANCELLED"].includes(String(invoice.status || "").toUpperCase()))
            .map((invoice, index) => {
                const total = Number(invoice.totalAmount ?? invoice.amount ?? 0);
                const paid = Number(invoice.paidAmount ?? 0);
                const balanceDue = invoice.balanceDue != null ? Number(invoice.balanceDue) : Math.max(0, total - paid);
                const delta = daysUntil(invoice.dueDate);
                const status = String(invoice.status || "OPEN").toUpperCase();
                return {
                    id: invoice.id ?? `invoice-${index}`,
                    description: `${invoice.clientName || "Client"} - ${invoice.invoiceNumber || "Invoice"}`,
                    amount: Math.max(0, balanceDue),
                    dueDate: parseAppDate(invoice.dueDate),
                    dueLabel: dueDateLabel(invoice.dueDate),
                    delta,
                    status,
                    isOverdue: status === "OVERDUE" || (delta !== null && delta < 0),
                };
            })
            .filter((invoice) => invoice.amount > 0)
            .sort(compareDueDates);

        const overdueInvoices = openInvoices.filter((invoice) => invoice.isOverdue);
        const futureInvoices = openInvoices.filter((invoice) => invoice.delta !== null && invoice.delta >= 0 && !invoice.isOverdue);
        const undatedInvoices = openInvoices.filter((invoice) => invoice.delta === null && !invoice.isOverdue);

        const expenseTransactions = transactions
            .filter((txn) => String(txn.type || "").toUpperCase() === "EXPENSE")
            .map((txn, index) => {
                const parsedDate = parseAppDate(txn.transactionDate || txn.date || txn.createdAt);
                const delta = daysUntil(parsedDate);
                return {
                    id: txn.id ?? `expense-${index}`,
                    description: txn.description || txn.vendorName || "Expense",
                    amount: Math.abs(Number(txn.amount || 0)),
                    dueDate: parsedDate,
                    dueLabel: parsedDate ? formatDate(parsedDate) : "No date",
                    delta,
                };
            })
            .filter((txn) => txn.amount > 0);

        const scheduledExpenses = expenseTransactions
            .filter((txn) => txn.delta !== null && txn.delta >= 0)
            .sort((a, b) => a.delta - b.delta)
            .map((txn) => ({
                ...txn,
                priority: txn.delta <= 7 ? "medium" : "low",
            }));

        const upcomingPayments = scheduledExpenses.slice(0, 5);

        const derivedForecast = FORECAST_WINDOWS.map((days) => {
            const inflow = futureInvoices
                .filter((invoice) => invoice.delta <= days)
                .reduce((sum, invoice) => sum + invoice.amount, 0);
            const outflow = scheduledExpenses
                .filter((txn) => txn.delta <= days)
                .reduce((sum, txn) => sum + txn.amount, 0);
            return {
                period: `Next ${days} days`,
                inflow,
                outflow,
                net: inflow - outflow,
                status: inflow - outflow >= 0 ? "positive" : "tight",
            };
        });

        const monthlyForecast = (cashFlowData.backendForecast || []).map((month) => {
            const income = Number(month.predictedIncome || 0);
            const expense = Number(month.predictedExpense || 0);
            return {
                month: month.month || "Projected month",
                income,
                expense,
                net: income - expense,
                confidence: Number(month.confidence || 0),
            };
        });

        const expectedIncome = openInvoices.slice(0, 5);

        const transactionIncome = transactions
            .filter((txn) => String(txn.type || "").toUpperCase() === "INCOME")
            .reduce((sum, txn) => sum + Math.abs(Number(txn.amount || 0)), 0);
        const transactionExpenses = transactions
            .filter((txn) => String(txn.type || "").toUpperCase() === "EXPENSE")
            .reduce((sum, txn) => sum + Math.abs(Number(txn.amount || 0)), 0);
        const revenue = Number(metrics.revenue ?? transactionIncome ?? 0);
        const totalExpenses = Number(metrics.expenses ?? transactionExpenses ?? 0);
        const expenseRatio = revenue > 0 ? totalExpenses / revenue : null;

        const derivedInsights = [];
        const overdueAmount = overdueInvoices.reduce((sum, invoice) => sum + invoice.amount, 0);

        if (overdueInvoices.length > 0) {
            derivedInsights.push({
                border: "#CD1C1840",
                bg: "#CD1C1810",
                title: "Collection Risk",
                titleColor: "#CD1C18",
                body: `${overdueInvoices.length} overdue invoice${overdueInvoices.length > 1 ? "s are" : " is"} tying up ${formatInr(overdueAmount)}. These are excluded from the forecast windows until collected.`,
            });
        }

        if (expenseRatio !== null) {
            if (expenseRatio > 0.5) {
                derivedInsights.push({
                    border: "#FFB30040",
                    bg: "#FFB30010",
                    title: "Expense Watch",
                    titleColor: "#FFB300",
                    body: `All-time operating expenses are ${Math.round(expenseRatio * 100)}% of revenue. Review large recurring outflows before they compress liquidity.`,
                });
            } else {
                derivedInsights.push({
                    border: "#4CBB1740",
                    bg: "#4CBB1710",
                    title: "Healthy Margin",
                    titleColor: "#4CBB17",
                    body: `All-time expense load is only ${Math.round(expenseRatio * 100)}% of revenue. That leaves room to fund growth without immediate cash stress.`,
                });
            }
        } else {
            derivedInsights.push({
                border: "#A0A0A040",
                bg: "#A0A0A010",
                title: "Revenue Data Needed",
                titleColor: "#A0A0A0",
                body: "No revenue has been recorded yet, so an expense-to-revenue ratio cannot be calculated.",
            });
        }

        if (undatedInvoices.length > 0) {
            const undatedAmount = undatedInvoices.reduce((sum, invoice) => sum + invoice.amount, 0);
            derivedInsights.push({
                border: "#60A5FA40",
                bg: "#60A5FA10",
                title: "Undated Receivables",
                titleColor: "#60A5FA",
                body: `${undatedInvoices.length} open invoice${undatedInvoices.length > 1 ? "s" : ""} worth ${formatInr(undatedAmount)} have no due date, so they are excluded from the dated forecast windows.`,
            });
        }

        if (futureInvoices.length > 0) {
            const nextInvoice = futureInvoices[0];
            derivedInsights.push({
                border: "#60A5FA40",
                bg: "#60A5FA10",
                title: "Signal",
                titleColor: "#60A5FA",
                body: `Expected collections are led by ${nextInvoice.description} at ${formatInr(nextInvoice.amount)}, due ${nextInvoice.dueLabel}. Prioritize that follow-up first.`,
            });
        } else {
            derivedInsights.push({
                border: "#60A5FA40",
                bg: "#60A5FA10",
                title: "Signal",
                titleColor: "#60A5FA",
                body: "No future-dated open invoices are available, so window inflows remain at ₹0 until invoices with due dates are added.",
            });
        }

        return {
            forecastData: derivedForecast,
            monthlyForecast,
            upcomingPayments,
            expectedIncome,
            insights: derivedInsights,
            hasFutureInvoices: futureInvoices.length > 0,
            hasScheduledExpenses: scheduledExpenses.length > 0,
        };
    }, [cashFlowData]);

    if (loading) {
        return (
            <div className="flex items-center justify-center h-64">
                <Loader2 className="h-8 w-8 animate-spin text-[#4CBB17]" />
            </div>
        );
    }

    return (
        <div className="flex flex-col gap-6">
            {/* ── Header ──────────────────────────────────────────────────────── */}
            <div className="flex items-center justify-between flex-wrap gap-4">
                <div>
                    <h1 className="mo-h1">Cash Flow</h1>
                    <p className="mo-text-secondary mt-1">Monitor and forecast your business cashflow</p>
                </div>
                <div className="flex gap-2">
                    {/* <button className="mo-btn-secondary flex items-center gap-2" disabled>
                        <Calendar className="h-4 w-4" /> Schedule Payments
                    </button>
                    <button className="mo-btn-primary flex items-center gap-2" onClick={fetchCashFlow}>
                        <TrendingUp className="h-4 w-4" /> Refresh Forecast
                    </button> */}
                </div>
            </div>

            {/* ── Forecast Cards ─────────────────────────────────────────────── */}
            <div className="grid gap-4 md:grid-cols-3">
                {forecastData.map((forecast, index) => (
                    <div key={index} className="mo-stat-card">
                        <div className="flex items-center justify-between mb-4">
                            <span className="text-sm font-semibold text-white">{forecast.period}</span>
                            <span className="text-xs px-2 py-0.5 rounded-md font-medium bg-[#4CBB1720] text-[#4CBB17] border border-[#4CBB1740]">
                                {forecast.status}
                            </span>
                        </div>
                        <div className="space-y-2">
                            <div className="flex justify-between text-sm">
                                <span className="text-[#A0A0A0]">Inflow</span>
                                <span className="font-medium text-[#4CBB17]">{formatInr(forecast.inflow)}</span>
                            </div>
                            <div className="flex justify-between text-sm">
                                <span className="text-[#A0A0A0]">Outflow</span>
                                <span className="font-medium text-[#CD1C18]">{formatInr(forecast.outflow)}</span>
                            </div>
                            <div className="flex justify-between text-base font-bold border-t border-[#2A2A2A] pt-3 mt-1">
                                <span className="text-white">Net</span>
                                <span style={{ color: forecast.net >= 0 ? "#4CBB17" : "#CD1C18" }}>
                                    {formatInr(forecast.net)}
                                </span>
                            </div>
                        </div>
                    </div>
                ))}
            </div>

            {(!hasFutureInvoices || !hasScheduledExpenses) && (
                <p className="text-xs text-[#A0A0A0] -mt-2">
                    {!hasFutureInvoices ? "No future-dated open invoices; inflow uses dated records only. " : ""}
                    {!hasScheduledExpenses ? "No future-dated expenses are scheduled; outflow is ₹0." : ""}
                </p>
            )}

            {/* ── Backend Monthly Forecast ───────────────────────────────────── */}
            {monthlyForecast.length > 0 && (
                <div className="mo-card">
                    <div className="flex items-center gap-2 mb-4">
                        <Calendar className="h-5 w-5 text-[#60A5FA]" />
                        <div>
                            <h2 className="mo-h2">Monthly Forecast</h2>
                            <p className="mo-text-secondary">Projected from your invoices and recorded expenses</p>
                        </div>
                    </div>
                    <div className="grid gap-4 md:grid-cols-3">
                        {monthlyForecast.map((month) => (
                            <div key={month.month} className="p-4 rounded-xl border border-[#2A2A2A] bg-[#111111]">
                                <div className="flex items-center justify-between mb-2">
                                    <span className="text-sm font-semibold text-white">{month.month}</span>
                                    <span className="text-[10px] uppercase tracking-wide text-[#A0A0A0]">
                                        {month.confidence > 0 ? `${Math.round(month.confidence * 100)}% confidence` : "Model estimate"}
                                    </span>
                                </div>
                                <div className="space-y-1 text-sm">
                                    <div className="flex justify-between">
                                        <span className="text-[#A0A0A0]">Income</span>
                                        <span className="font-medium text-[#4CBB17]">{formatInr(month.income)}</span>
                                    </div>
                                    <div className="flex justify-between">
                                        <span className="text-[#A0A0A0]">Expense</span>
                                        <span className="font-medium text-[#CD1C18]">{formatInr(month.expense)}</span>
                                    </div>
                                    <div className="flex justify-between font-bold border-t border-[#2A2A2A] pt-2 mt-2">
                                        <span className="text-white">Net</span>
                                        <span style={{ color: month.net >= 0 ? "#4CBB17" : "#CD1C18" }}>
                                            {formatInr(month.net)}
                                        </span>
                                    </div>
                                </div>
                            </div>
                        ))}
                    </div>
                </div>
            )}

            {/* ── Payments & Income ──────────────────────────────────────────── */}
            <div className="grid gap-6 md:grid-cols-2">
                {/* Upcoming Payments */}
                <div className="mo-card">
                    <div className="flex items-center gap-2 mb-4">
                        <TrendingDown className="h-5 w-5 text-[#CD1C18]" />
                        <div>
                            <h2 className="mo-h2">Upcoming Payments</h2>
                            <p className="mo-text-secondary">Scheduled outgoing payments</p>
                        </div>
                    </div>
                    <div className="space-y-2">
                        {upcomingPayments.length === 0 && (
                            <p className="text-sm text-[#A0A0A0]">No upcoming payments with scheduled dates. Past expenses are not shown here.</p>
                        )}
                        {upcomingPayments.map((payment) => (
                            <div
                                key={payment.id}
                                className="flex items-center justify-between p-3 rounded-xl border border-[#2A2A2A] bg-[#111111] hover:border-[#3A3A3A] transition-colors"
                            >
                                <div className="flex-1 min-w-0 mr-3">
                                    <p className="font-medium text-white text-sm truncate">{payment.description}</p>
                                    <p className="text-xs text-[#A0A0A0] mt-0.5">Date: {payment.dueLabel}</p>
                                </div>
                                <div className="flex items-center gap-2 flex-shrink-0">
                                    <span className={`text-xs px-2 py-0.5 rounded-md font-medium border ${PRIORITY_BADGE[payment.priority]}`}>
                                        {payment.priority}
                                    </span>
                                    <span className="font-bold text-[#CD1C18] text-sm">
                                        {formatInr(payment.amount)}
                                    </span>
                                </div>
                            </div>
                        ))}
                    </div>
                </div>

                {/* Expected Income */}
                <div className="mo-card">
                    <div className="flex items-center gap-2 mb-4">
                        <TrendingUp className="h-5 w-5 text-[#4CBB17]" />
                        <div>
                            <h2 className="mo-h2">Expected Income</h2>
                            <p className="mo-text-secondary">Anticipated incoming payments</p>
                        </div>
                    </div>
                    <div className="space-y-2">
                        {expectedIncome.length === 0 && (
                            <p className="text-sm text-[#A0A0A0]">No open invoices found, so there are no expected receipts to show.</p>
                        )}
                        {expectedIncome.map((income) => (
                            <div
                                key={income.id}
                                className="flex items-center justify-between p-3 rounded-xl border border-[#2A2A2A] bg-[#111111] hover:border-[#3A3A3A] transition-colors"
                            >
                                <div className="flex-1 min-w-0 mr-3">
                                    <p className="font-medium text-white text-sm truncate">{income.description}</p>
                                    <p className="text-xs text-[#A0A0A0] mt-0.5">
                                        Expected: {income.dueLabel}{income.isOverdue ? " (overdue)" : ""}
                                    </p>
                                </div>
                                <span className="font-bold text-[#4CBB17] text-sm flex-shrink-0">
                                    {formatInr(income.amount)}
                                </span>
                            </div>
                        ))}
                    </div>
                </div>
            </div>

            {/* ── AI Insights ──────────────────────────────────────────────────── */}
            <div className="mo-card">
                <div className="flex items-center gap-2 mb-5">
                    <AlertTriangle className="h-5 w-5 text-[#FFB300]" />
                    <div>
                        <h2 className="mo-h2">Cashflow Insights</h2>
                        <p className="mo-text-secondary">Derived from live invoices, transactions, and finance metrics</p>
                    </div>
                </div>
                <div className="grid gap-4 md:grid-cols-3">
                    {insights.map(({ border, bg, title, titleColor, body }) => (
                        <div
                            key={title}
                            className="p-4 rounded-xl border"
                            style={{ borderColor: border, backgroundColor: bg }}
                        >
                            <h4 className="font-semibold text-sm mb-1.5" style={{ color: titleColor }}>{title}</h4>
                            <p className="text-sm text-[#A0A0A0] leading-relaxed">{body}</p>
                        </div>
                    ))}
                </div>
            </div>
        </div>
    );
}
