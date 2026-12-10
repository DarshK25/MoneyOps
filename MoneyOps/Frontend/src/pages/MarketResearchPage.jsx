import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { MarketResearchDashboard } from "@/components/MarketResearchDashboard";
import { AlertCircle, Loader2, RefreshCw } from "lucide-react";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";

export default function MarketResearchPage() {
    const [isHydrated, setIsHydrated] = useState(false);
    const [loading, setLoading] = useState(true);
    const [data, setData] = useState(null);
    const [error, setError] = useState(null);
    const { orgId, userId, loading: onboardingLoading } = useOnboardingStatus();

    useEffect(() => {
        setIsHydrated(true);
        if (onboardingLoading) return;
        if (orgId) {
            fetchMarketData();
        } else {
            setLoading(false);
        }
    }, [orgId, onboardingLoading]);

    async function fetchMarketData(forceRefresh = false) {
        if (!orgId) {
            setLoading(false);
            return;
        }
        setLoading(true);
        setError(null);
        try {
            const params = {
                org_uuid: orgId,
                business_id: 1,
                user_id: userId || "",
            };
            if (forceRefresh) params.force_refresh = true;
            const json = await api.get("/api/v1/market/intelligence", params);
            const payload = json.data ?? json;
            setData(payload && typeof payload === "object" ? payload : null);
        } catch (err) {
            console.error("Failed to load market intelligence", err);
            setError(err?.message || "Unable to load market intelligence right now.");
            setData(null);
        } finally {
            setLoading(false);
        }
    }

    if (!isHydrated || onboardingLoading || loading) {
        return (
            <div className="flex h-64 items-center justify-center">
                <Loader2 className="h-8 w-8 animate-spin text-[#4CBB17]" />
            </div>
        );
    }

    if (!orgId) {
        return (
            <div className="mo-card flex flex-col items-center gap-3 p-8 text-center">
                <AlertCircle className="h-8 w-8 text-[#FFB300]" />
                <div>
                    <h2 className="mo-h2">Market research is not ready yet</h2>
                    <p className="mo-text-secondary mt-1">
                        Finish your workspace setup to load live market intelligence for your business.
                    </p>
                </div>
            </div>
        );
    }

    return (
        <div className="flex flex-col gap-6">
            {error && (
                <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[#CD1C1840] bg-[#CD1C1810] p-4">
                    <div className="flex items-start gap-3">
                        <AlertCircle className="mt-0.5 h-5 w-5 flex-shrink-0 text-[#CD1C18]" />
                        <div>
                            <p className="text-sm font-semibold text-white">Could not load market intelligence</p>
                            <p className="text-sm text-[#A0A0A0]">{error}</p>
                        </div>
                    </div>
                    <button
                        type="button"
                        onClick={() => fetchMarketData(true)}
                        className="mo-btn-secondary flex items-center gap-2 text-sm"
                    >
                        <RefreshCw className="h-4 w-4" /> Retry
                    </button>
                </div>
            )}
            <MarketResearchDashboard
                businessId={1}
                data={data}
                onRefresh={() => fetchMarketData(true)}
            />
        </div>
    );
}
