import { useEffect, useState } from "react";
import { ComplianceDashboard } from "@/components/ComplianceDashboard";
import { Loader2 } from "lucide-react";
import { api } from "@/lib/api";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import { useSearchParams } from "react-router-dom";

function unwrapResponse(res) {
    if (res == null) return null;
    let payload = res;
    // The shared api client returns { data, status }.
    if (typeof payload === "object" && !Array.isArray(payload) && "data" in payload && "status" in payload) {
        payload = payload.data;
    }
    // Some services wrap the payload once more as { data: {...} }.
    if (payload && typeof payload === "object" && !Array.isArray(payload) && "data" in payload) {
        const inner = payload.data;
        if (inner && typeof inner === "object" && !Array.isArray(inner) && !("content" in payload)) {
            payload = inner;
        }
    }
    return payload;
}

export default function CompliancePage() {
    const [searchParams] = useSearchParams();
    const { userId: internalUserId, orgId: internalOrgId, loading: onboardingLoading } = useOnboardingStatus();
    const [isHydrated, setIsHydrated] = useState(false);
    const [businessId] = useState(1);
    const [loading, setLoading] = useState(true);
    const [complianceData, setComplianceData] = useState(null);
    const initialTab = searchParams.get("tab") || "overview";

    async function fetchComplianceStatus() {
        if (!internalUserId || !internalOrgId) {
            setLoading(false);
            return;
        }

        setLoading(true);
        try {
            // /api/compliance/status already contains gstSummary, auditReadiness and issues.
            // Only fetch the TDS obligations breakdown separately for the TDS tab detail.
            const [statusRes, tdsRes] = await Promise.all([
                api.get(`/api/compliance/status`, { businessId, userId: internalUserId }).catch(() => null),
                api.get("/api/compliance/tds/obligations").catch(() => null),
            ]);

            const statusPayload = unwrapResponse(statusRes) || {};
            const tdsPayload = unwrapResponse(tdsRes) || {};

            const gstSummary = statusPayload.gstSummary || {};
            const auditReadiness = statusPayload.auditReadiness || {};
            const issues = Array.isArray(statusPayload.issues) ? statusPayload.issues : [];
            const tdsSummary = statusPayload.tdsSummary || {};

            const tdsObligations = {
                ...tdsPayload,
                totalTdsToDeduct: tdsPayload.totalTdsToDeduct ?? tdsSummary.payable ?? 0,
                totalTdsCredits: tdsPayload.totalTdsCredits ?? tdsSummary.credits ?? 0,
                netTdsPosition: tdsPayload.netTdsPosition ?? tdsSummary.net ?? 0,
                payableTdsObligations: Array.isArray(tdsPayload.payableTdsObligations)
                    ? tdsPayload.payableTdsObligations
                    : [],
            };

            setComplianceData({
                ...statusPayload,
                gstSummary,
                tdsObligations,
                auditReadiness,
                issues,
            });
        } catch (error) {
            console.error(error);
        } finally {
            setLoading(false);
        }
    }

    useEffect(() => {
        setIsHydrated(true);
    }, []);

    useEffect(() => {
        if (!onboardingLoading) {
            fetchComplianceStatus();
        }
    }, [onboardingLoading, internalUserId, internalOrgId]);

    if (!isHydrated || loading || onboardingLoading) {
        return (
            <div className="flex items-center justify-center h-64">
                <Loader2 className="h-8 w-8 animate-spin text-[#4CBB17]" />
            </div>
        );
    }

    return (
        <div className="flex flex-col gap-6">
            <ComplianceDashboard
                businessId={businessId}
                data={complianceData}
                onRefresh={fetchComplianceStatus}
                initialTab={initialTab}
            />
        </div>
    );
}
