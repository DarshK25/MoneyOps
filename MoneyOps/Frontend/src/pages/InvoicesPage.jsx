import { useState, useEffect, useCallback } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import {
    DropdownMenu,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuTrigger,
    DropdownMenuSeparator,
} from "@/components/ui/dropdown-menu";
import {
    Plus,
    IndianRupee,
    Loader2,
    RefreshCw,
    Eye,
    Send,
    Download,
    MoreVertical,
    Search,
    Trash2,
    ChevronLeft,
    ChevronRight,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { authClient } from "@/lib/auth";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import { formatDate, parseDate } from "@/lib/utils";

const STATUS_STYLES = {
    paid: "mo-badge-success",
    sent: { backgroundColor: "#3B82F620", color: "#60A5FA", border: "1px solid #3B82F640", borderRadius: "6px", padding: "2px 8px", fontSize: "12px", fontWeight: "500", display: "inline-flex" },
    overdue: "mo-badge-danger",
    draft: "mo-badge-neutral",
};

const STATUS_BADGE_CLASS = (status) => {
    const s = status?.toLowerCase() || "draft";
    const map = {
        paid: "inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-[#4CBB1720] text-[#4CBB17] border border-[#4CBB1740]",
        sent: "inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-[#60A5FA20] text-[#60A5FA] border border-[#60A5FA40]",
        overdue: "inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-[#CD1C1820] text-[#CD1C18] border border-[#CD1C1840]",
        draft: "inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-[#A0A0A020] text-[#A0A0A0] border border-[#A0A0A040]",
        cancelled: "inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-[#A0A0A020] text-[#A0A0A0] border border-[#A0A0A040]",
    };
    return map[s] ?? map.draft;
};

const TABS = ["all", "draft", "sent", "paid", "overdue", "cancelled"];

export default function InvoicesPage() {
    const { userId: internalUserId, orgId: internalOrgId } = useOnboardingStatus();
    const navigate = useNavigate();
    const [invoices, setInvoices] = useState([]);
    const [loading, setLoading] = useState(true);
    const [activeTab, setActiveTab] = useState("all");
    const [searchQuery, setSearchQuery] = useState("");
    const [debouncedSearch, setDebouncedSearch] = useState("");
    const [actionLoading, setActionLoading] = useState(null);
    const [page, setPage] = useState(0);
    const [totalPages, setTotalPages] = useState(1);
    const [totalElements, setTotalElements] = useState(0);
    const [summary, setSummary] = useState(null);
    const pageSize = 20;

    // Debounce the search box so typing does not fire a request per keystroke.
    useEffect(() => {
        const handle = setTimeout(() => {
            setDebouncedSearch(searchQuery.trim());
            setPage(0);
        }, 350);
        return () => clearTimeout(handle);
    }, [searchQuery]);

    useEffect(() => {
        if (internalUserId && internalOrgId) {
            fetchInvoices();
            fetchSummary();
        }
    }, [internalUserId, internalOrgId, activeTab, page, debouncedSearch]);

    const fetchInvoices = useCallback(async () => {
        try {
            setLoading(true);
            const params = new URLSearchParams({
                page: page.toString(),
                size: pageSize.toString(),
            });
            if (activeTab !== "all") params.append("status", activeTab.toUpperCase());
            if (debouncedSearch) params.append("search", debouncedSearch);

            const data = await api.get(`/api/invoices?${params.toString()}`);
            const content = data?.data?.content || data?.content || data || [];
            setInvoices(Array.isArray(content) ? content : []);
            setTotalPages(data?.data?.totalPages || data?.totalPages || 1);
            setTotalElements(data?.data?.totalElements ?? data?.totalElements ?? 0);
        } catch {
            toast.error("Failed to load invoices");
            setInvoices([]);
            setTotalPages(1);
            setTotalElements(0);
        } finally {
            setLoading(false);
        }
    }, [activeTab, page, debouncedSearch]);

    const fetchSummary = useCallback(async () => {
        try {
            const response = await api.get("/api/invoices/summary");
            setSummary(response?.data ?? response ?? null);
        } catch {
            setSummary(null);
        }
    }, []);

    const handleRefresh = () => {
        fetchInvoices();
        fetchSummary();
    };

    const handleViewInvoice = (invoice) => {
        const id = invoice.id || invoice._id;
        if (id) navigate(`/invoices/${id}`);
    };

    const handleDeleteInvoice = async (invoice) => {
        const id = invoice.id || invoice._id;
        if (!window.confirm(`Delete invoice #${invoice.invoiceNumber}?`)) return;

        setActionLoading(id);
        try {
            await api.delete(`/api/invoices/${id}`);
            toast.success("Invoice deleted");
            fetchInvoices();
            fetchSummary();
        } catch (error) {
            toast.error(error.message);
        } finally {
            setActionLoading(null);
        }
    };

    const handleSendInvoice = async (invoice) => {
        const normalizedStatus = invoice.status?.toLowerCase();
        if (!["draft", "sent"].includes(normalizedStatus)) {
            toast.error(normalizedStatus === "paid" ? "Paid invoices cannot be sent." : "This invoice cannot be sent in its current status.");
            return;
        }
        if (!invoice.clientEmail?.trim()) {
            toast.error("No email address found for this client");
            return;
        }
        setActionLoading(invoice.id || invoice._id);
        try {
            const id = invoice.id || invoice._id;
            await api.patch(`/api/invoices/${id}/send`);
            toast.success(normalizedStatus === "sent"
                ? `Invoice re-sent to ${invoice.clientEmail}`
                : `Invoice emailed to ${invoice.clientEmail}`);
            fetchInvoices();
            fetchSummary();
        } catch (error) {
            toast.error(error?.message || "Failed to send invoice");
        } finally {
            setActionLoading(null);
        }
    };

    const canEmailInvoice = (invoice) => {
        const normalizedStatus = invoice.status?.toLowerCase();
        return ["draft", "sent"].includes(normalizedStatus) && !!invoice.clientEmail?.trim();
    };

    const handleDownloadInvoice = async (invoice) => {
        const id = invoice.id || invoice._id;
        setActionLoading(id);
        try {
            toast.info("Preparing your PDF...");
            const token = authClient.getToken();
            if (!token) throw new Error("Your session expired. Please sign in again.");
            const res = await fetch(`/api/invoices/${id}/download`, {
                headers: {
                    "Authorization": `Bearer ${token}`,
                    "X-User-Id": internalUserId,
                    "X-Org-Id": internalOrgId
                }
            });
            if (!res.ok) throw new Error("We couldn't generate that PDF. Please try again.");
            const blob = await res.blob();
            const url = window.URL.createObjectURL(blob);
            const a = document.createElement("a");
            a.href = url;
            a.download = `invoice-${invoice.invoiceNumber}.pdf`;
            document.body.appendChild(a);
            a.click();
            window.URL.revokeObjectURL(url);
            document.body.removeChild(a);
            toast.success("Invoice downloaded successfully");
        } catch (error) {
            toast.error(error?.message || "Failed to download invoice");
        } finally {
            setActionLoading(null);
        }
    };

    // Org-wide aggregates come from the backend summary endpoint, never from the
    // current page (which only holds up to `pageSize` invoices).
    const stats = {
        total: summary?.total ?? totalElements,
        paid: summary?.paid ?? 0,
        pending: summary?.pending ?? 0,
        overdue: summary?.overdue ?? 0,
        paidAmount: Number(summary?.paidAmount ?? 0),
    };

    const getPaymentLabel = (invoice) => {
        const paymentStatus = invoice.paymentStatus?.toUpperCase();
        if (paymentStatus === "PAID") {
            return invoice.paymentDate ? formatDate(invoice.paymentDate) : "Paid";
        }
        if (paymentStatus === "PARTIAL") {
            const amount = Number(invoice.amountPaid || 0);
            return amount > 0
                ? `Part-paid (₹${amount.toLocaleString("en-IN")})`
                : "Part-paid";
        }
        if (paymentStatus === "UNPAID") {
            return "Not paid";
        }
        // Fallback for older API responses that predate paymentStatus.
        if (invoice.status?.toLowerCase() === "paid") {
            return invoice.paymentDate ? formatDate(invoice.paymentDate) : "Paid";
        }
        if (Number(invoice.amountPaid || 0) > 0) {
            return `Part-paid (₹${Number(invoice.amountPaid).toLocaleString("en-IN")})`;
        }
        return "Not paid";
    };

    const handleTabChange = (tab) => {
        setActiveTab(tab);
        setPage(0);
    };

    return (
        <div className="flex flex-col gap-6">
            {/* ── Header ──────────────────────────────────────────────────────── */}
            <div className="flex items-center justify-between flex-wrap gap-4">
                <div>
                    <h1 className="mo-h1">Invoices</h1>
                    <p className="mo-text-secondary mt-1">Manage and track your invoices</p>
                </div>
                <div className="flex items-center gap-2">
                    <button
                        className="mo-btn-secondary flex items-center gap-2"
                        onClick={handleRefresh}
                        disabled={loading}
                        aria-label="Refresh invoices"
                    >
                        <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
                    </button>
                    <Link to="/invoices/new">
                        <button className="mo-btn-primary flex items-center gap-2">
                            <Plus className="h-4 w-4" /> New Invoice
                        </button>
                    </Link>
                </div>
            </div>

            {/* ── Stats ───────────────────────────────────────────────────────── */}
            <div className="grid gap-4 md:grid-cols-4">
                <div className="mo-stat-card">
                    <p className="text-sm text-[#A0A0A0] mb-2">Total Invoices</p>
                    <div className="text-3xl font-bold text-white">{stats.total}</div>
                </div>
                <div className="mo-stat-card">
                    <p className="text-sm text-[#A0A0A0] mb-2">Paid</p>
                    <div className="text-3xl font-bold text-[#4CBB17]">{stats.paid}</div>
                    <p className="text-xs text-[#A0A0A0] mt-1">₹{stats.paidAmount.toLocaleString("en-IN")}</p>
                </div>
                <div className="mo-stat-card">
                    <p className="text-sm text-[#A0A0A0] mb-2">Pending</p>
                    <div className="text-3xl font-bold text-white">{stats.pending}</div>
                </div>
                <div className="mo-stat-card">
                    <p className="text-sm text-[#A0A0A0] mb-2">Overdue</p>
                    <div className="text-3xl font-bold text-[#CD1C18]">{stats.overdue}</div>
                </div>
            </div>

            {/* ── Search + Tabs ───────────────────────────────────────────────── */}
            <div className="flex flex-wrap items-center gap-4">
                <div className="relative flex-1 max-w-md">
                    <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#A0A0A0]" />
                    <input
                        placeholder="Search invoices…"
                        value={searchQuery}
                        onChange={(e) => setSearchQuery(e.target.value)}
                        className="mo-input w-full pl-10 pr-4 py-2 text-sm focus:outline-none"
                        style={{
                            backgroundColor: "#1A1A1A",
                            border: "1px solid #2A2A2A",
                            borderRadius: "8px",
                            color: "#ffffff",
                            width: "100%",
                        }}
                    />
                </div>
                <div className="flex items-center gap-2 flex-wrap">
                    {TABS.map((tab) => (
                        <button
                            key={tab}
                            onClick={() => handleTabChange(tab)}
                            className={`px-3 py-1.5 rounded-lg text-sm font-medium capitalize transition-all ${activeTab === tab
                                ? "bg-[#4CBB17] text-black"
                                : "bg-[#1A1A1A] text-[#A0A0A0] border border-[#2A2A2A] hover:border-[#4CBB17] hover:text-white"
                                }`}
                        >
                            {tab}
                        </button>
                    ))}
                </div>
            </div>

            {/* ── Invoice List ─────────────────────────────────────────────────── */}
            {loading ? (
                <div className="flex flex-col gap-3">
                    {[...Array(5)].map((_, i) => (
                        <div key={i} className="mo-card !py-4 animate-pulse">
                            <div className="flex items-start justify-between flex-wrap gap-4">
                                {/* Left */}
                                <div className="space-y-2 flex-1">
                                    <div className="flex items-center gap-2">
                                        <div className="h-5 w-32 bg-[#2A2A2A] rounded"></div>
                                        <div className="h-5 w-16 bg-[#2A2A2A] rounded"></div>
                                    </div>
                                    <div className="h-4 w-48 bg-[#2A2A2A] rounded"></div>
                                </div>

                                {/* Right */}
                                <div className="flex items-center gap-4">
                                    <div className="grid grid-cols-2 md:grid-cols-4 gap-6">
                                        {[...Array(4)].map((_, j) => (
                                            <div key={j} className="space-y-1">
                                                <div className="h-3 w-16 bg-[#2A2A2A] rounded"></div>
                                                <div className="h-4 w-20 bg-[#2A2A2A] rounded"></div>
                                            </div>
                                        ))}
                                    </div>
                                    <div className="h-8 w-8 bg-[#2A2A2A] rounded"></div>
                                </div>
                            </div>
                        </div>
                    ))}
                </div>
            ) : invoices.length === 0 ? (
                <div className="mo-card flex flex-col items-center justify-center py-16 border-dashed">
                    <div className="rounded-full bg-[#1A1A1A] p-6 mb-4 border border-[#2A2A2A]">
                        <IndianRupee className="h-12 w-12 text-[#A0A0A0]" />
                    </div>
                    <h3 className="text-xl font-semibold text-white mb-2">No Invoices Found</h3>
                    <p className="text-[#A0A0A0] mb-6 text-center max-w-sm text-sm">
                        {activeTab === "all"
                            ? "Create your first invoice to get started with billing."
                            : `No ${activeTab} invoices found.`}
                    </p>
                    <Link to="/invoices/new">
                        <button className="mo-btn-primary flex items-center gap-2">
                            <Plus className="h-4 w-4" /> Create Invoice
                        </button>
                    </Link>
                </div>
            ) : (
                <div className="flex flex-col gap-3">
                    {invoices.map((invoice) => (
                        <div
                            key={invoice.id || invoice._id}
                            className="mo-card !py-4 cursor-pointer"
                            onClick={() => handleViewInvoice(invoice)}
                        >
                            <div className="flex items-start justify-between flex-wrap gap-4">
                                {/* Left */}
                                <div className="space-y-1.5">
                                    <div className="flex items-center gap-2 flex-wrap">
                                        <h3 className="text-base font-semibold text-white">
                                            Invoice #{invoice.invoiceNumber}
                                        </h3>
                                        <span className={STATUS_BADGE_CLASS(invoice.status)}>
                                            {invoice.status}
                                        </span>
                                    </div>
                                    <p className="text-sm text-[#A0A0A0]">
                                        {invoice.clientName || invoice.notes || "No client"}
                                    </p>
                                </div>

                                {/* Right */}
                                <div className="flex items-center gap-4">
                                    <div className="grid grid-cols-2 md:grid-cols-4 gap-6 text-sm">
                                        <div>
                                            <p className="text-[#A0A0A0] mb-0.5 text-xs">Amount</p>
                                            <p className="font-semibold text-white">
                                                ₹{invoice.totalAmount?.toLocaleString("en-IN")}
                                            </p>
                                        </div>
                                        <div>
                                            <p className="text-[#A0A0A0] mb-0.5 text-xs">Issue Date</p>
                                            <p className="font-medium text-white">
                                                {formatDate(invoice.issueDate)}
                                            </p>
                                        </div>
                                        <div>
                                            <p className="text-[#A0A0A0] mb-0.5 text-xs">Due Date</p>
                                            <p className="font-medium text-white">
                                                {formatDate(invoice.dueDate)}
                                            </p>
                                        </div>
                                        <div>
                                            <p className="text-[#A0A0A0] mb-0.5 text-xs">Payment</p>
                                            <p className="font-medium text-white">
                                                {getPaymentLabel(invoice)}
                                            </p>
                                        </div>
                                    </div>
                                    <div onClick={(e) => e.stopPropagation()}>
                                        <DropdownMenu>
                                            <DropdownMenuTrigger asChild>
                                                <button className="p-2 rounded-lg hover:bg-[#2A2A2A] text-[#A0A0A0] hover:text-white transition-colors">
                                                    <MoreVertical className="h-4 w-4" />
                                                </button>
                                            </DropdownMenuTrigger>
                                            <DropdownMenuContent align="end" className="bg-[#1A1A1A] border-[#2A2A2A]">
                                                <DropdownMenuItem
                                                    onClick={() => handleViewInvoice(invoice)}
                                                    className="text-white hover:bg-[#2A2A2A] cursor-pointer"
                                                >
                                                    <Eye className="h-4 w-4 mr-2" /> View
                                                </DropdownMenuItem>
                                                <DropdownMenuItem
                                                    onClick={(e) => { e.stopPropagation(); handleSendInvoice(invoice); }}
                                                    disabled={actionLoading === (invoice.id || invoice._id) || !canEmailInvoice(invoice)}
                                                    className="text-white hover:bg-[#2A2A2A] cursor-pointer"
                                                >
                                                    {actionLoading === (invoice.id || invoice._id) ? (
                                                        <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                                                    ) : (
                                                        <Send className="h-4 w-4 mr-2" />
                                                    )}
                                                    {invoice.status?.toLowerCase() === "sent" ? "Resend" : "Send"}
                                                </DropdownMenuItem>
                                                <DropdownMenuItem
                                                    onClick={(e) => { e.stopPropagation(); handleDownloadInvoice(invoice); }}
                                                    disabled={actionLoading === (invoice.id || invoice._id)}
                                                    className="text-white hover:bg-[#2A2A2A] cursor-pointer"
                                                >
                                                    {actionLoading === (invoice.id || invoice._id) ? (
                                                        <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                                                    ) : (
                                                        <Download className="h-4 w-4 mr-2" />
                                                    )}
                                                    Download
                                                </DropdownMenuItem>
                                                <DropdownMenuSeparator className="bg-[#2A2A2A]" />
                                                <DropdownMenuItem
                                                    onClick={(e) => { e.stopPropagation(); handleDeleteInvoice(invoice); }}
                                                    disabled={actionLoading === (invoice.id || invoice._id)}
                                                    className="text-red-500 hover:bg-[#CD1C1820] cursor-pointer"
                                                >
                                                    <Trash2 className="h-4 w-4 mr-2" /> Delete
                                                </DropdownMenuItem>
                                            </DropdownMenuContent>
                                        </DropdownMenu>
                                    </div>
                                </div>
                            </div>
                        </div>
                    ))}
                </div>
            )}

        {totalPages > 1 && (
            <div className="flex items-center justify-center gap-2 mt-6">
                <button
                    onClick={() => setPage(p => Math.max(0, p - 1))}
                    disabled={page === 0}
                    className="mo-btn-secondary flex items-center gap-2 disabled:opacity-50"
                >
                    <ChevronLeft className="h-4 w-4" />
                </button>
                <span className="text-sm text-[#A0A0A0]">
                    Page {page + 1} of {totalPages}
                </span>
                <button
                    onClick={() => setPage(p => Math.min(totalPages - 1, p + 1))}
                    disabled={page >= totalPages - 1}
                    className="mo-btn-secondary flex items-center gap-2 disabled:opacity-50"
                >
                    <ChevronRight className="h-4 w-4" />
                </button>
            </div>
        )}
    </div>
);
}
