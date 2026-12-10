import { SidebarProvider, SidebarInset, SidebarTrigger } from "@/components/ui/sidebar"
import { AppSidebar } from "@/components/AppSidebar"
import { Outlet, useLocation } from "react-router-dom"
import { VoiceCallAgent } from "./VoiceCallAgent"
import { Separator } from "@/components/ui/separator"
import { useCallback } from "react"
import { useUser } from "@/contexts/AuthContext"

const PAGE_TITLES = {
    "/dashboard": "Dashboard",
    "/cashflow": "Cash Flow",
    "/transactions": "Transactions",
    "/documents": "Documents",
    "/settings": "Settings",
    "/invoices": "Invoices",
    "/invoices/new": "New Invoice",
    "/invoices/recurring": "Recurring Invoices",
    "/invoices/bulk": "Bulk Upload",
    "/clients": "Clients",
    "/crm": "Clients & Receivables",
    "/market": "Market Intelligence",
    "/finance": "Finance",
    "/intelligence": "Finance Intelligence",
    "/compliance": "Compliance",
    "/agent": "AI Agent",
    "/agent/chat": "Agent Chat",
    "/team": "Teams",
};

export default function DashboardLayout() {
    const { pathname } = useLocation();
    const { user } = useUser();
    const isDemoMode =
        user?.email === "demo@moneyops.in" ||
        user?.email === "recruiter@moneyops.in" ||
        (typeof window !== "undefined" && localStorage.getItem("moneyops_demo_session") === "true");
    const pageTitle = Object.entries(PAGE_TITLES).find(([key]) => pathname.startsWith(key))?.[1] ?? "Dashboard";

    // Fired by VoiceCallAgent when an invoice is successfully created via voice.
    // Dispatches a custom window event so any mounted page (e.g. InvoicesPage)
    // can refresh its data without needing prop-drilling.
    const handleVoiceAction = useCallback((action) => {
        if (action.type === "invoice_created") {
            window.dispatchEvent(new CustomEvent("voice:invoice-created"));
        } else if (action.type === "client_created") {
            window.dispatchEvent(new CustomEvent("voice:client-created"));
        }
    }, []);

    return (
        <SidebarProvider>
            <AppSidebar />
            <SidebarInset className="bg-black">
                {/* Top bar */}
                <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-[#2A2A2A] bg-black px-4 sticky top-0 z-40">
                    <div className="flex items-center gap-3">
                        <SidebarTrigger className="text-[#A0A0A0] hover:text-[#4CBB17] hover:bg-transparent -ml-1 transition-colors" />
                        <Separator orientation="vertical" className="h-4 bg-[#2A2A2A]" />
                        <span className="text-sm font-medium text-[#A0A0A0]">{pageTitle}</span>
                    </div>
                    {isDemoMode && (
                        <div className="hidden sm:flex items-center gap-2 rounded-full border border-[#F59E0B40] bg-[#F59E0B12] px-3 py-1 text-[11px] text-[#FCD34D]">
                            <span className="h-1.5 w-1.5 rounded-full bg-[#F59E0B] animate-pulse" />
                            <span>Demo Workspace (VoltNest Energy) · Actions are recorded</span>
                        </div>
                    )}
                </header>

                {/* Page content */}
                <div className="flex flex-1 flex-col bg-black min-h-screen min-w-0 overflow-x-hidden">
                    <div className="p-3 sm:p-5 lg:p-6 max-w-[1200px] w-full mx-auto min-w-0">
                        <Outlet />
                    </div>
                </div>

                {/* Floating voice agent */}
                <VoiceCallAgent onActionExec={handleVoiceAction} />
            </SidebarInset>
        </SidebarProvider>
    )
}
