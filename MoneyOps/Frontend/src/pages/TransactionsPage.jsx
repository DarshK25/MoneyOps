import { useState, useEffect, useMemo } from "react";
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from "@/components/ui/select";
import {
    Dialog,
    DialogContent,
    DialogHeader,
    DialogTitle,
    DialogTrigger,
} from "@/components/ui/dialog";
import {
    Search,
    Loader2,
    Plus,
    Upload,
    Lightbulb,
    FileSpreadsheet,
    Download,
    CheckCircle2,
    Sparkles,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import { parseBankStatementCsv, SAMPLE_BANK_CSV } from "@/lib/csvStatementParser";
import { TablePageSkeleton } from "@/components/ui/PageSkeletons";

const CATEGORIES = [
    { value: "hardware", label: "Hardware / Parts", color: "#3B82F6" },
    { value: "salaries", label: "Salaries", color: "#8B5CF6" },
    { value: "fuel", label: "Fuel / Transport", color: "#F59E0B" },
    { value: "rent", label: "Rent / Office", color: "#10B981" },
    { value: "software", label: "Software / Tools", color: "#EC4899" },
    { value: "utilities", label: "Utilities", color: "#06B6D4" },
    { value: "marketing", label: "Marketing", color: "#F97316" },
    { value: "travel", label: "Travel", color: "#6366F1" },
    { value: "uncategorized", label: "Uncategorized", color: "#6B7280" },
];

const ALL_MONTHS_VALUE = "all";

function toMonthKey(value) {
    if (!value) return "";
    if (Array.isArray(value) && value.length >= 2) {
        return `${value[0]}-${String(value[1]).padStart(2, "0")}`;
    }
    const str = String(value);
    const match = str.match(/^(\d{4})[-,](\d{1,2})/);
    if (match) {
        return `${match[1]}-${match[2].padStart(2, "0")}`;
    }
    return str.slice(0, 7);
}

function toDisplayDate(value) {
    if (!value) return null;
    if (Array.isArray(value) && value.length >= 3) {
        return new Date(Number(value[0]), Number(value[1]) - 1, Number(value[2]));
    }
    return new Date(value);
}

function buildTransactionIdempotencyKey(payload) {
    const amount = Number(payload.amount || 0).toFixed(2);
    const date = payload.transactionDate || payload.date || "";
    const type = String(payload.type || "").toUpperCase();
    const description = String(payload.description || "").trim().toLowerCase();
    const vendor = String(payload.vendor || "").trim().toLowerCase();
    return `txn:${type}:${date}:${amount}:${description}:${vendor}`;
}

function getTransactionCategoryDisplay(txn) {
    const type = String(txn.type || "").toUpperCase();
    if (type === "INCOME") {
        return {
            label: "Payment Received",
            color: "#4CBB17",
        };
    }

    const normalizedCategory = String(txn.category || "").toLowerCase();
    const matched = CATEGORIES.find((category) => category.value === normalizedCategory);
    return matched || CATEGORIES[CATEGORIES.length - 1];
}

export default function TransactionsPage() {
    const { userId: internalUserId, orgId: internalOrgId } = useOnboardingStatus();
    
    const [transactions, setTransactions] = useState([]);
    const [invoices, setInvoices] = useState([]);
    const [orgName, setOrgName] = useState("MoneyOps Workspace");
    const [loading, setLoading] = useState(true);
    const [searchQuery, setSearchQuery] = useState("");
    const [filterCategory, setFilterCategory] = useState("all");
    const [isAddOpen, setIsAddOpen] = useState(false);
    const [isUploadOpen, setIsUploadOpen] = useState(false);
    const [selectedMonth, setSelectedMonth] = useState(ALL_MONTHS_VALUE);
    const [aiInsight, setAiInsight] = useState(null);
    const [isSavingTransaction, setIsSavingTransaction] = useState(false);
    const [csvFileName, setCsvFileName] = useState("");
    const [csvPreviewRows, setCsvPreviewRows] = useState([]);
    const [isCategorizingCsv, setIsCategorizingCsv] = useState(false);
    const [isImportingCsv, setIsImportingCsv] = useState(false);
    
    const [newTransaction, setNewTransaction] = useState({
        amount: "",
        type: "expense",
        category: "",
        description: "",
        vendor: "",
        vendorGstin: "",
        vendorPan: "",
        gstAmount: "",
        itcEligible: false,
        hasReceipt: false,
        date: new Date().toISOString().split("T")[0],
    });

    useEffect(() => {
        if (internalUserId && internalOrgId) {
            fetchTransactions();
        }
    }, [internalUserId, internalOrgId]);

    const fetchTransactions = async () => {
        try {
            setLoading(true);

            const [txData, invoiceData, orgData] = await Promise.all([
                api.get("/api/transactions"),
                api.get("/api/invoices").catch(() => ({ content: [], data: [] })),
                api.get("/api/org/my").catch(() => ({ data: null })),
            ]);

            const txns = Array.isArray(txData) ? txData : txData?.data?.content || txData?.content || txData.transactions || [];
            setTransactions(txns);

            const invs = Array.isArray(invoiceData) ? invoiceData : invoiceData?.data?.content || invoiceData?.content || invoiceData?.data || [];
            setInvoices(invs);

            const org = orgData?.data?.data ?? orgData?.data;
            setOrgName(org?.legalName || org?.name || "MoneyOps Workspace");
        } catch (err) {
            console.error("Failed to fetch transactions", err);
            toast.error("Failed to load transactions");
            setTransactions([]);
            setInvoices([]);
        } finally {
            setLoading(false);
        }
    };

    const fetchAiInsight = async () => {
        const totalExpenses = visibleTransactions
            .filter((t) => String(t.type).toUpperCase() === "EXPENSE")
            .reduce((sum, t) => sum + Math.abs(Number(t.amount || 0)), 0);
        const totalIncome = visibleTransactions
            .filter((t) => String(t.type).toUpperCase() === "INCOME")
            .reduce((sum, t) => sum + Math.abs(Number(t.amount || 0)), 0);
        const scopedRevenue = invoices
            .filter((inv) => selectedMonth === ALL_MONTHS_VALUE || String(inv.issueDate || "").startsWith(selectedMonth))
            .reduce((sum, inv) => sum + Number(inv.totalAmount || 0), 0);
        const selectedMonthLabel = selectedMonth === ALL_MONTHS_VALUE
            ? "all recorded periods"
            : monthOptions.find((m) => m.value === selectedMonth)?.label || selectedMonth;

        if (!transactions.length && !invoices.length) {
            setAiInsight("No live transactions or invoices were found for this workspace yet. Record transactions or create invoices first, then this page can summarize actual performance.");
            return;
        }

        if (!visibleTransactions.length) {
            setAiInsight(`Invoices raised in ${selectedMonthLabel} total ₹${scopedRevenue.toLocaleString("en-IN")}, but there are no recorded transactions in that period. That means billing exists, while operating cash movements have not been captured here yet.`);
            return;
        }

        setAiInsight(`For ${selectedMonthLabel}, recorded expenses are ₹${totalExpenses.toLocaleString("en-IN")} and recorded income transactions are ₹${totalIncome.toLocaleString("en-IN")}. Invoices raised in the same period total ₹${scopedRevenue.toLocaleString("en-IN")}. Use invoices for billed revenue and this page for actual money movement.`);
    };

    useEffect(() => {
        fetchAiInsight();
    }, [transactions, invoices, selectedMonth]);

    const monthOptions = useMemo(() => {
        const keys = new Set();

        transactions.forEach((txn) => {
            const key = toMonthKey(txn.transactionDate || txn.date || txn.createdAt);
            if (key) keys.add(key);
        });

        invoices.forEach((invoice) => {
            const key = toMonthKey(invoice.issueDate);
            if (key) keys.add(key);
        });

        const derived = Array.from(keys)
            .filter(Boolean)
            .sort((a, b) => b.localeCompare(a))
            .map((value) => {
                const parsed = new Date(`${value}-01T00:00:00`);
                return {
                    value,
                    label: Number.isNaN(parsed.getTime())
                        ? value
                        : parsed.toLocaleDateString("en-IN", { month: "long", year: "numeric" }),
                };
            });

        return [{ value: ALL_MONTHS_VALUE, label: "All time" }, ...derived];
    }, [transactions, invoices]);

    const visibleTransactions = useMemo(() => (
        transactions.filter((txn) => (
            selectedMonth === ALL_MONTHS_VALUE
            || toMonthKey(txn.transactionDate || txn.date || txn.createdAt) === selectedMonth
        ))
    ), [transactions, selectedMonth]);

    const handleAddTransaction = async () => {
        if (!newTransaction.amount || !newTransaction.description) {
            toast.error("Please fill in amount and description");
            return;
        }
        if (isSavingTransaction) {
            return;
        }
        
        try {
            setIsSavingTransaction(true);
            const payload = {
                ...newTransaction,
                amount: parseFloat(newTransaction.amount),
                type: newTransaction.type === "income" ? "INCOME" : "EXPENSE",
                transactionDate: newTransaction.date,
                vendorName: newTransaction.vendor,
                vendorGstin: newTransaction.vendorGstin || null,
                vendorPan: newTransaction.vendorPan || null,
                gstAmount: newTransaction.gstAmount ? parseFloat(newTransaction.gstAmount) : null,
                itcEligible: newTransaction.type === "expense" ? Boolean(newTransaction.itcEligible) : false,
                hasReceipt: newTransaction.type === "expense" ? Boolean(newTransaction.hasReceipt) : false,
            };
            await api.post("/api/transactions", {
                ...payload,
                idempotencyKey: buildTransactionIdempotencyKey(payload),
            });
            toast.success("Transaction added successfully");
            
            setIsAddOpen(false);
            setNewTransaction({
                amount: "",
                type: "expense",
                category: "",
                description: "",
                vendor: "",
                vendorGstin: "",
                vendorPan: "",
                gstAmount: "",
                itcEligible: false,
                hasReceipt: false,
                date: new Date().toISOString().split("T")[0],
            });
            fetchTransactions();
        } catch {
            toast.error("Could not save transaction");
        } finally {
            setIsSavingTransaction(false);
        }
    };

    const stats = {
        totalExpenses: visibleTransactions
            .filter((t) => String(t.type).toUpperCase() === "EXPENSE")
            .reduce((sum, t) => sum + Math.abs(Number(t.amount || 0)), 0),
        totalIncome: visibleTransactions
            .filter((t) => String(t.type).toUpperCase() === "INCOME")
            .reduce((sum, t) => sum + Math.abs(Number(t.amount || 0)), 0),
        grossRevenue: invoices
            .filter((inv) => selectedMonth === ALL_MONTHS_VALUE || String(inv.issueDate || "").startsWith(selectedMonth))
            .reduce((sum, inv) => sum + Number(inv.totalAmount || 0), 0),
        uncategorized: visibleTransactions.filter((t) => (
            String(t.type).toUpperCase() === "EXPENSE"
            && (String(t.category || "").toLowerCase() === "uncategorized" || !t.category)
        )).length,
    };
    const netMargin = stats.grossRevenue > 0
        ? (((stats.grossRevenue - stats.totalExpenses) / stats.grossRevenue) * 100)
        : 0;

    const categoryBreakdown = CATEGORIES.map(cat => {
        const catTransactions = visibleTransactions.filter(
            (t) => t.category === cat.value && String(t.type).toUpperCase() === "EXPENSE"
        );
        const total = catTransactions.reduce((sum, t) => sum + Math.abs(Number(t.amount || 0)), 0);
        return { ...cat, total, count: catTransactions.length };
    }).filter(c => c.total > 0).sort((a, b) => b.total - a.total);

    const filteredTransactions = visibleTransactions.filter(txn => {
        const matchesSearch = !searchQuery ||
            txn.description?.toLowerCase().includes(searchQuery.toLowerCase()) ||
            txn.vendor?.toLowerCase().includes(searchQuery.toLowerCase()) ||
            txn.category?.toLowerCase().includes(searchQuery.toLowerCase());
        const matchesCategory = filterCategory === "all" || txn.category === filterCategory;
        return matchesSearch && matchesCategory;
    }).sort((a, b) => new Date(b.transactionDate || b.date) - new Date(a.transactionDate || a.date));

    const handleCsvText = async (text, filename) => {
        setCsvFileName(filename || "statement.csv");
        setIsCategorizingCsv(true);
        try {
            const parsed = parseBankStatementCsv(text);
            let categorized = parsed.map((row, idx) => ({
                ...row,
                index: idx,
                category: row.type === "INCOME" ? "payment_received" : "uncategorized",
                vendor: row.vendor || row.description.split(/[\s/\-]+/).slice(0, 3).join(" "),
                itcEligible: false,
            }));

            try {
                const resp = await api.post("/api/v1/agent/categorize-transactions", { rows: parsed });
                const aiItems = resp?.data?.items || resp?.items;
                if (Array.isArray(aiItems) && aiItems.length) {
                    categorized = aiItems;
                }
            } catch (aiErr) {
                console.warn("AI categorization unavailable, using local parser defaults:", aiErr);
            }

            setCsvPreviewRows(categorized);
            toast.success(`Parsed ${categorized.length} transaction(s) — review categories and import.`);
        } catch (err) {
            toast.error(err?.message || "Could not parse CSV statement");
            setCsvPreviewRows([]);
        } finally {
            setIsCategorizingCsv(false);
        }
    };

    const handleCsvFileChange = async (event) => {
        const file = event.target.files?.[0];
        if (!file) return;
        const text = await file.text();
        await handleCsvText(text, file.name);
        event.target.value = "";
    };

    const handleDownloadSampleCsv = () => {
        const blob = new Blob([SAMPLE_BANK_CSV], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = "moneyops-sample-bank-statement.csv";
        link.click();
        URL.revokeObjectURL(url);
    };

    const handleConfirmCsvImport = async () => {
        if (!csvPreviewRows.length || isImportingCsv) return;
        setIsImportingCsv(true);
        try {
            const payload = csvPreviewRows.map((row) => ({
                amount: Number(row.amount || 0),
                type: row.type === "INCOME" ? "INCOME" : "EXPENSE",
                category: row.type === "INCOME" ? "payment_received" : (row.category || "uncategorized"),
                description: row.description,
                vendor: row.vendor || "",
                vendorName: row.vendor || "",
                transactionDate: row.transactionDate,
                itcEligible: row.type === "EXPENSE" ? Boolean(row.itcEligible) : false,
                hasReceipt: false,
                bankMatched: true,
                source: "CSV_IMPORT",
            }));
            const res = await api.post("/api/transactions/bulk-import", payload);
            const result = res?.data ?? res ?? {};
            const imported = result.importedCount ?? payload.length;
            const skipped = result.skippedCount ?? 0;
            toast.success(
                skipped > 0
                    ? `Imported ${imported} transaction(s) (${skipped} duplicate(s) skipped).`
                    : `Imported ${imported} transaction(s) into your ledger!`
            );
            setIsUploadOpen(false);
            setCsvPreviewRows([]);
            setCsvFileName("");
            api.invalidateCache("/api/transactions");
            fetchTransactions();
        } catch (err) {
            toast.error(err?.message || "Failed to import CSV transactions");
        } finally {
            setIsImportingCsv(false);
        }
    };

    const handleExportCsv = () => {
        if (!filteredTransactions.length) {
            toast.error("No transactions to export");
            return;
        }
        const headers = ["Date", "Description", "Category", "Vendor", "Type", "Amount"];
        const lines = [
            headers.join(","),
            ...filteredTransactions.map((t) => [
                t.transactionDate || t.date || "",
                `"${String(t.description || "").replace(/"/g, '""')}"`,
                t.category || "uncategorized",
                `"${String(t.vendor || t.vendorName || "").replace(/"/g, '""')}"`,
                String(t.type || "").toUpperCase(),
                Math.abs(Number(t.amount || 0)),
            ].join(",")),
        ];
        const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `moneyops-transactions-${selectedMonth}.csv`;
        link.click();
        URL.revokeObjectURL(url);
    };

    const inputStyle = {
        backgroundColor: "#1A1A1A",
        border: "1px solid #2A2A2A",
        borderRadius: "8px",
        color: "#ffffff",
        padding: "10px 12px",
        fontSize: "14px",
        width: "100%",
        outline: "none",
    };

    return (
        <div className="flex flex-col gap-6">
            {/* Header */}
            <div className="flex items-center justify-between flex-wrap gap-4">
                <div>
                    <h1 className="mo-h1">Transactions</h1>
                    <p className="mo-text-secondary mt-1">{orgName} · {monthOptions.find(m => m.value === selectedMonth)?.label || "All time"}</p>
                </div>
                
                <div className="flex items-center gap-3 flex-wrap">
                    <Select value={selectedMonth} onValueChange={setSelectedMonth}>
                        <SelectTrigger className="bg-[#1A1A1A] border-[#2A2A2A] text-white w-[160px]">
                            <SelectValue />
                        </SelectTrigger>
                        <SelectContent className="bg-[#1A1A1A] border-[#2A2A2A]">
                            {monthOptions.map(m => (
                                <SelectItem key={m.value} value={m.value} className="text-white">{m.label}</SelectItem>
                            ))}
                        </SelectContent>
                    </Select>

                    <Dialog open={isAddOpen} onOpenChange={setIsAddOpen}>
                        <DialogTrigger asChild>
                            <button className="mo-btn-primary flex items-center gap-2">
                                <Plus className="h-4 w-4" /> Add Transaction
                            </button>
                        </DialogTrigger>
                        <DialogContent className="max-h-[90vh] overflow-y-auto bg-[#111111] border-[#2A2A2A] text-white">
                            <DialogHeader>
                                <DialogTitle className="text-white">Add Transaction</DialogTitle>
                            </DialogHeader>
                            <div className="grid gap-4 py-4">
                                <div className="grid grid-cols-2 gap-4">
                                    <div className="grid gap-2">
                                        <label className="text-sm font-medium text-[#A0A0A0]">Amount *</label>
                                        <input
                                            type="number"
                                            placeholder="0.00"
                                            value={newTransaction.amount}
                                            onChange={(e) => setNewTransaction(p => ({ ...p, amount: e.target.value }))}
                                            style={inputStyle}
                                        />
                                    </div>
                                    <div className="grid gap-2">
                                        <label className="text-sm font-medium text-[#A0A0A0]">Type</label>
                                        <Select value={newTransaction.type} onValueChange={(val) => setNewTransaction(p => ({ ...p, type: val }))}>
                                            <SelectTrigger className="bg-[#1A1A1A] border-[#2A2A2A] text-white">
                                                <SelectValue />
                                            </SelectTrigger>
                                            <SelectContent className="bg-[#1A1A1A] border-[#2A2A2A]">
                                                <SelectItem value="expense" className="text-white hover:bg-[#2A2A2A]">Expense</SelectItem>
                                                <SelectItem value="income" className="text-white hover:bg-[#2A2A2A]">Income</SelectItem>
                                            </SelectContent>
                                        </Select>
                                    </div>
                                </div>
                                <div className="grid gap-2">
                                    <label className="text-sm font-medium text-[#A0A0A0]">Category</label>
                                    <Select value={newTransaction.category} onValueChange={(val) => setNewTransaction(p => ({ ...p, category: val }))}>
                                        <SelectTrigger className="bg-[#1A1A1A] border-[#2A2A2A] text-white">
                                            <SelectValue placeholder="Select category" />
                                        </SelectTrigger>
                                        <SelectContent className="bg-[#1A1A1A] border-[#2A2A2A]">
                                            {CATEGORIES.map(cat => (
                                                <SelectItem key={cat.value} value={cat.value} className="text-white hover:bg-[#2A2A2A]">{cat.label}</SelectItem>
                                            ))}
                                        </SelectContent>
                                    </Select>
                                </div>
                                <div className="grid gap-2">
                                    <label className="text-sm font-medium text-[#A0A0A0]">Description *</label>
                                    <input
                                        placeholder="Transaction description"
                                        value={newTransaction.description}
                                        onChange={(e) => setNewTransaction(p => ({ ...p, description: e.target.value }))}
                                        style={inputStyle}
                                    />
                                </div>
                                <div className="grid gap-2">
                                    <label className="text-sm font-medium text-[#A0A0A0]">Vendor</label>
                                    <input
                                        placeholder="Vendor name (optional)"
                                        value={newTransaction.vendor}
                                        onChange={(e) => setNewTransaction(p => ({ ...p, vendor: e.target.value }))}
                                        style={inputStyle}
                                    />
                                </div>
                                {newTransaction.type === "expense" && (
                                    <>
                                        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                                            <div className="grid gap-2">
                                                <label className="text-sm font-medium text-[#A0A0A0]">Vendor GSTIN</label>
                                                <input
                                                    placeholder="27ABCDE1234F1Z5"
                                                    value={newTransaction.vendorGstin}
                                                    onChange={(e) => setNewTransaction(p => ({ ...p, vendorGstin: e.target.value.toUpperCase() }))}
                                                    style={inputStyle}
                                                    maxLength={15}
                                                />
                                            </div>
                                            <div className="grid gap-2">
                                                <label className="text-sm font-medium text-[#A0A0A0]">Vendor PAN</label>
                                                <input
                                                    placeholder="ABCDE1234F"
                                                    value={newTransaction.vendorPan}
                                                    onChange={(e) => setNewTransaction(p => ({ ...p, vendorPan: e.target.value.toUpperCase() }))}
                                                    style={inputStyle}
                                                    maxLength={10}
                                                />
                                            </div>
                                        </div>
                                        <div className="grid gap-2">
                                            <label className="text-sm font-medium text-[#A0A0A0]">GST Amount</label>
                                            <input
                                                type="number"
                                                placeholder="Leave blank to auto-derive where possible"
                                                value={newTransaction.gstAmount}
                                                onChange={(e) => setNewTransaction(p => ({ ...p, gstAmount: e.target.value }))}
                                                style={inputStyle}
                                            />
                                        </div>
                                        <div className="grid gap-3 rounded-lg border border-[#2A2A2A] bg-[#161616] p-3">
                                            <label className="flex items-center justify-between gap-3 text-sm text-white">
                                                <span>Eligible for ITC</span>
                                                <input
                                                    type="checkbox"
                                                    checked={newTransaction.itcEligible}
                                                    onChange={(e) => setNewTransaction(p => ({ ...p, itcEligible: e.target.checked }))}
                                                />
                                            </label>
                                            <label className="flex items-center justify-between gap-3 text-sm text-white">
                                                <span>Receipt or tax invoice available</span>
                                                <input
                                                    type="checkbox"
                                                    checked={newTransaction.hasReceipt}
                                                    onChange={(e) => setNewTransaction(p => ({ ...p, hasReceipt: e.target.checked }))}
                                                />
                                            </label>
                                        </div>
                                    </>
                                )}
                                <div className="grid gap-2">
                                    <label className="text-sm font-medium text-[#A0A0A0]">Date</label>
                                    <input
                                        type="date"
                                        value={newTransaction.date}
                                        onChange={(e) => setNewTransaction(p => ({ ...p, date: e.target.value }))}
                                        style={{ ...inputStyle, colorScheme: "dark" }}
                                    />
                                </div>
                                <button
                                    onClick={handleAddTransaction}
                                    className="mo-btn-primary w-full disabled:opacity-50"
                                    disabled={isSavingTransaction}
                                >
                                    {isSavingTransaction ? "Saving..." : "Save Transaction"}
                                </button>
                            </div>
                        </DialogContent>
                    </Dialog>
                </div>
            </div>

            {/* Stats Cards */}
            <div className="grid gap-4 md:grid-cols-4">
                <div className="mo-stat-card">
                    <p className="text-sm text-[#A0A0A0] mb-1">Total Expenses</p>
                    <div className="text-2xl font-bold text-white">₹{stats.totalExpenses.toLocaleString("en-IN")}</div>
                    <p className="text-xs text-[#A0A0A0] mt-1">Live transaction data</p>
                </div>
                <div className="mo-stat-card">
                    <p className="text-sm text-[#A0A0A0] mb-1">Gross Revenue</p>
                    <div className="text-2xl font-bold text-[#4CBB17]">₹{stats.grossRevenue.toLocaleString("en-IN")}</div>
                    <p className="text-xs text-[#A0A0A0] mt-1">
                        {selectedMonth === ALL_MONTHS_VALUE ? "All time" : "For selected period"}
                    </p>
                </div>
                <div className="mo-stat-card">
                    <p className="text-sm text-[#A0A0A0] mb-1">Net Margin</p>
                    <div className="text-2xl font-bold text-white">{netMargin.toFixed(1)}%</div>
                    <p className="text-xs text-[#A0A0A0] mt-1">Revenue minus expenses</p>
                </div>
                <div className="mo-stat-card">
                    <p className="text-sm text-[#A0A0A0] mb-1">Uncategorized</p>
                    <div className="text-2xl font-bold text-[#F59E0B]">{stats.uncategorized}</div>
                    <p className="text-xs text-[#A0A0A0] mt-1">Needs review</p>
                </div>
            </div>

            {/* Import & Category Breakdown */}
            <div className="grid md:grid-cols-3 gap-6">
                {/* Import Statement */}
                <div className="mo-card flex flex-col justify-between">
                    <div>
                        <div className="flex items-center justify-between mb-3">
                            <h3 className="font-semibold text-white">Import Bank Statement</h3>
                            <span className="text-[10px] px-2 py-0.5 rounded-full bg-[#4CBB1720] text-[#4CBB17] border border-[#4CBB1740]">
                                AI Auto-Tag
                            </span>
                        </div>
                        <p className="text-sm text-[#A0A0A0] mb-3">
                            Upload bank statement CSVs to auto-capture expenses and deposits.
                        </p>
                        <p className="text-xs text-[#777] mb-4">
                            Supports HDFC, ICICI, SBI, Axis, Kotak, or any Date/Narration/Debit/Credit CSV. AI extracts vendors and categories before saving.
                        </p>
                    </div>
                    <Dialog open={isUploadOpen} onOpenChange={setIsUploadOpen}>
                        <DialogTrigger asChild>
                            <button className="mo-btn-secondary w-full flex items-center justify-center gap-2 hover:border-[#4CBB17]">
                                <Upload className="h-4 w-4 text-[#4CBB17]" /> Import CSV Statement
                            </button>
                        </DialogTrigger>
                        <DialogContent className="w-[min(94vw,64rem)] max-w-5xl max-h-[90vh] overflow-y-auto bg-[#111111] border-[#2A2A2A] text-white">
                            <DialogHeader>
                                <DialogTitle className="flex items-center gap-2 text-white">
                                    <FileSpreadsheet className="h-5 w-5 text-[#4CBB17]" />
                                    Import Bank Statement CSV
                                </DialogTitle>
                            </DialogHeader>
                            <div className="flex flex-col gap-4 py-3 min-w-0">
                                <div className="border-2 border-dashed border-[#2A2A2A] rounded-xl p-6 text-center bg-[#0D0D0D]">
                                    <Upload className="h-8 w-8 mx-auto mb-3 text-[#4CBB17]" />
                                    <p className="text-sm text-white font-medium mb-1">
                                        {csvFileName ? `Loaded: ${csvFileName}` : "Upload your net-banking CSV statement"}
                                    </p>
                                    <p className="text-xs text-[#888] mb-4">
                                        AI automatically detects Date, Narration, Debit/Credit, Vendor, and Expense Category.
                                    </p>
                                    <div className="flex flex-wrap items-center justify-center gap-3">
                                        <label className="mo-btn-primary cursor-pointer inline-flex items-center gap-2 text-sm">
                                            <Upload className="h-4 w-4" />
                                            Choose CSV File
                                            <input type="file" accept=".csv,text/csv" onChange={handleCsvFileChange} className="hidden" />
                                        </label>
                                        <button
                                            type="button"
                                            onClick={() => handleCsvText(SAMPLE_BANK_CSV, "sample-bank-statement.csv")}
                                            className="mo-btn-secondary inline-flex items-center gap-2 text-sm"
                                        >
                                            <Sparkles className="h-4 w-4 text-[#4CBB17]" />
                                            Load Sample Statement
                                        </button>
                                        <button
                                            type="button"
                                            onClick={handleDownloadSampleCsv}
                                            className="text-xs text-[#A0A0A0] hover:text-white inline-flex items-center gap-1 underline"
                                        >
                                            <Download className="h-3.5 w-3.5" />
                                            Download template
                                        </button>
                                    </div>
                                </div>

                                {isCategorizingCsv && (
                                    <div className="flex items-center justify-center gap-2 py-6 text-sm text-[#A0A0A0]">
                                        <Loader2 className="h-5 w-5 animate-spin text-[#4CBB17]" />
                                        AI is analyzing and categorizing statement rows…
                                    </div>
                                )}

                                {csvPreviewRows.length > 0 && !isCategorizingCsv && (
                                    <div className="space-y-3">
                                        <div className="flex items-center justify-between">
                                            <p className="text-sm font-semibold text-white flex items-center gap-2">
                                                <CheckCircle2 className="h-4 w-4 text-[#4CBB17]" />
                                                Preview &amp; Edit ({csvPreviewRows.length} rows ready)
                                            </p>
                                            <button
                                                type="button"
                                                onClick={() => { setCsvPreviewRows([]); setCsvFileName(""); }}
                                                className="text-xs text-[#A0A0A0] hover:text-white"
                                            >
                                                Clear
                                            </button>
                                        </div>
                                        <div className="max-h-72 overflow-y-auto rounded-xl border border-[#2A2A2A]">
                                            <table className="w-full text-xs">
                                                <thead className="bg-[#181818] sticky top-0">
                                                    <tr className="border-b border-[#2A2A2A] text-[#888]">
                                                        <th className="py-2 px-3 text-left">Date</th>
                                                        <th className="py-2 px-3 text-left">Description</th>
                                                        <th className="py-2 px-3 text-left">Vendor</th>
                                                        <th className="py-2 px-3 text-left">Category</th>
                                                        <th className="py-2 px-3 text-right">Amount</th>
                                                        <th className="py-2 px-3 text-center">Type</th>
                                                    </tr>
                                                </thead>
                                                <tbody>
                                                    {csvPreviewRows.map((row, idx) => (
                                                        <tr key={idx} className="border-b border-[#1D1D1D]">
                                                            <td className="py-2 px-3 text-[#CCC] whitespace-nowrap">{row.transactionDate}</td>
                                                            <td className="py-2 px-3 text-white max-w-[220px] truncate" title={row.description}>{row.description}</td>
                                                            <td className="py-2 px-3">
                                                                <input
                                                                    value={row.vendor || ""}
                                                                    onChange={(e) => {
                                                                        const next = [...csvPreviewRows];
                                                                        next[idx] = { ...next[idx], vendor: e.target.value };
                                                                        setCsvPreviewRows(next);
                                                                    }}
                                                                    className="w-28 rounded bg-[#1A1A1A] border border-[#2A2A2A] px-2 py-1 text-white"
                                                                />
                                                            </td>
                                                            <td className="py-2 px-3">
                                                                {row.type === "INCOME" ? (
                                                                    <span className="text-[#4CBB17] font-medium">Payment Received</span>
                                                                ) : (
                                                                    <select
                                                                        value={row.category || "uncategorized"}
                                                                        onChange={(e) => {
                                                                            const next = [...csvPreviewRows];
                                                                            next[idx] = { ...next[idx], category: e.target.value };
                                                                            setCsvPreviewRows(next);
                                                                        }}
                                                                        className="rounded bg-[#1A1A1A] border border-[#2A2A2A] px-2 py-1 text-white"
                                                                    >
                                                                        {CATEGORIES.map((c) => (
                                                                            <option key={c.value} value={c.value}>{c.label}</option>
                                                                        ))}
                                                                    </select>
                                                                )}
                                                            </td>
                                                            <td className="py-2 px-3 text-right font-semibold text-white">
                                                                ₹{Number(row.amount || 0).toLocaleString("en-IN")}
                                                            </td>
                                                            <td className="py-2 px-3 text-center">
                                                                <span className={`px-1.5 py-0.5 rounded text-[10px] font-medium ${row.type === "INCOME" ? "bg-[#4CBB1720] text-[#4CBB17]" : "bg-[#F59E0B20] text-[#F59E0B]"}`}>
                                                                    {row.type}
                                                                </span>
                                                            </td>
                                                        </tr>
                                                    ))}
                                                </tbody>
                                            </table>
                                        </div>
                                        <div className="flex justify-end gap-3 pt-2">
                                            <button
                                                type="button"
                                                onClick={() => setIsUploadOpen(false)}
                                                className="mo-btn-secondary text-sm"
                                            >
                                                Cancel
                                            </button>
                                            <button
                                                type="button"
                                                onClick={handleConfirmCsvImport}
                                                disabled={isImportingCsv}
                                                className="mo-btn-primary text-sm flex items-center gap-2 disabled:opacity-50"
                                            >
                                                {isImportingCsv ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                                                {isImportingCsv ? "Importing..." : `Import ${csvPreviewRows.length} Transactions`}
                                            </button>
                                        </div>
                                    </div>
                                )}
                            </div>
                        </DialogContent>
                    </Dialog>
                </div>

                {/* By Category */}
                <div className="mo-card md:col-span-2">
                    <div className="flex items-center justify-between mb-4">
                        <h3 className="font-semibold text-white">By Category</h3>
                        <Select value={selectedMonth} onValueChange={setSelectedMonth}>
                            <SelectTrigger className="bg-transparent border-0 text-xs text-[#666] w-auto">
                                <SelectValue />
                            </SelectTrigger>
                            <SelectContent className="bg-[#1A1A1A] border-[#2A2A2A]">
                                {monthOptions.map(m => (
                                    <SelectItem key={m.value} value={m.value} className="text-white text-xs">{m.label}</SelectItem>
                                ))}
                            </SelectContent>
                        </Select>
                    </div>
                    <div className="space-y-3">
                        {categoryBreakdown.map(cat => (
                            <div key={cat.value} className="flex items-center gap-3">
                                <div className="w-2 h-2 rounded-full" style={{ backgroundColor: cat.color }} />
                                <div className="flex-1">
                                    <div className="flex justify-between text-sm">
                                        <span className="text-white">{cat.label}</span>
                                        <span className="text-white font-medium">₹{cat.total.toLocaleString("en-IN")}</span>
                                    </div>
                                    <div className="mt-1 h-1.5 bg-[#1A1A1A] rounded-full overflow-hidden">
                                        <div
                                            className="h-full rounded-full transition-all"
                                            style={{
                                                width: `${(cat.total / stats.totalExpenses) * 100}%`,
                                                backgroundColor: cat.color
                                            }}
                                        />
                                    </div>
                                </div>
                            </div>
                        ))}
                    </div>
                </div>
            </div>

            {/* AI Insight */}
            {aiInsight && (
                <div className="mo-card !bg-gradient-to-r from-[#1a1a2e] to-[#16213e] border-[#4CBB1740]">
                    <div className="flex items-start gap-3">
                        <div className="p-2 rounded-lg bg-[#4CBB1720]">
                            <Lightbulb className="h-5 w-5 text-[#4CBB17]" />
                        </div>
                        <div className="flex-1">
                            <h3 className="font-semibold text-white mb-2">Operational insight</h3>
                            <p className="text-sm text-[#CCC] leading-relaxed">{aiInsight}</p>
                        </div>
                    </div>
                </div>
            )}

            {/* Transactions Table */}
            <div className="mo-card">
                <div className="flex items-center justify-between mb-4">
                    <h3 className="font-semibold text-white">All transactions — {monthOptions.find(m => m.value === selectedMonth)?.label || "All time"}</h3>
                    <div className="flex items-center gap-3">
                        <div className="relative">
                            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-[#666]" />
                            <input
                                placeholder="Filter"
                                value={searchQuery}
                                onChange={(e) => setSearchQuery(e.target.value)}
                                className="pl-9 pr-4 py-2 rounded-lg text-sm text-white placeholder-[#666] bg-[#1A1A1A] border border-[#2A2A2A]"
                            />
                        </div>
                        <Select value={filterCategory} onValueChange={setFilterCategory}>
                            <SelectTrigger className="bg-[#1A1A1A] border-[#2A2A2A] text-white w-[140px]">
                                <SelectValue />
                            </SelectTrigger>
                            <SelectContent className="bg-[#1A1A1A] border-[#2A2A2A]">
                                <SelectItem value="all" className="text-white">All Categories</SelectItem>
                                {CATEGORIES.map(cat => (
                                    <SelectItem key={cat.value} value={cat.value} className="text-white">{cat.label}</SelectItem>
                                ))}
                            </SelectContent>
                        </Select>
                        <Select value={selectedMonth} onValueChange={setSelectedMonth}>
                            <SelectTrigger className="bg-[#1A1A1A] border-[#2A2A2A] text-white w-[160px]">
                                <SelectValue />
                            </SelectTrigger>
                            <SelectContent className="bg-[#1A1A1A] border-[#2A2A2A]">
                                {monthOptions.map(m => (
                                    <SelectItem key={m.value} value={m.value} className="text-white">{m.label}</SelectItem>
                                ))}
                            </SelectContent>
                        </Select>
                        <button type="button" onClick={handleExportCsv} className="mo-btn-secondary text-sm">Export</button>
                    </div>
                </div>

                {loading ? (
                    <TablePageSkeleton rows={6} />
                ) : (
                    <div className="overflow-x-auto">
                        <table className="w-full min-w-[980px] table-fixed text-sm">
                            <thead>
                                <tr className="border-b border-[#2A2A2A]">
                                    <th className="w-[100px] text-left py-3 px-4 text-[#666] font-medium">Date</th>
                                    <th className="w-[42%] text-left py-3 px-4 text-[#666] font-medium">Description</th>
                                    <th className="w-[160px] text-left py-3 px-4 text-[#666] font-medium">Category</th>
                                    <th className="w-[240px] text-left py-3 px-4 text-[#666] font-medium">Vendor</th>
                                    <th className="w-[130px] text-right py-3 px-4 text-[#666] font-medium">Amount</th>
                                    <th className="w-[90px] text-left py-3 px-4 text-[#666] font-medium">Type</th>
                                </tr>
                            </thead>
                            <tbody>
                                {filteredTransactions.map(txn => {
                                    const categoryDisplay = getTransactionCategoryDisplay(txn);
                                    const displayDate = toDisplayDate(txn.transactionDate || txn.date || txn.createdAt);
                                    return (
                                        <tr key={txn.id} className="border-b border-[#1A1A1A] hover:bg-[#111111] transition-colors">
                                            <td className="py-3 px-4 text-[#CCC]">
                                                {displayDate && !Number.isNaN(displayDate.getTime())
                                                    ? displayDate.toLocaleDateString("en-IN", { day: "2-digit", month: "short" })
                                                    : "—"}
                                            </td>
                                            <td className="py-3 px-4 text-white font-medium break-words">{txn.description || "Recorded transaction"}</td>
                                            <td className="py-3 px-4">
                                                <span
                                                    className="inline-flex max-w-full whitespace-nowrap rounded px-2 py-1 text-xs font-medium"
                                                    style={{ backgroundColor: `${categoryDisplay.color}20`, color: categoryDisplay.color }}
                                                    title={categoryDisplay.label}
                                                >
                                                    {categoryDisplay.label}
                                                </span>
                                            </td>
                                            <td className="py-3 px-4 text-[#CCC] truncate" title={txn.vendor || txn.vendorName || txn.clientName || txn.referenceNumber || "—"}>{txn.vendor || txn.vendorName || txn.clientName || txn.referenceNumber || "—"}</td>
                                            <td className="py-3 px-4 text-right text-white font-semibold">
                                                ₹{Math.abs(Number(txn.amount || 0)).toLocaleString("en-IN")}
                                            </td>
                                            <td className="py-3 px-4 text-[#CCC]">{String(txn.type || "").toUpperCase()}</td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        </table>
                        {filteredTransactions.length === 0 && (
                            <div className="text-center py-12 text-[#666]">
                                No transactions found for this filter
                            </div>
                        )}
                    </div>
                )}
            </div>

        </div>
    );
}
