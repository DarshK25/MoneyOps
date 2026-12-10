import { useEffect, useState } from "react";
import { ComplianceDashboard } from "@/components/ComplianceDashboard";
import { DetailPageSkeleton } from "@/components/ui/PageSkeletons";
import { toast } from "sonner";
import { Loader2 } from "lucide-react";

export default function ComplianceAgentPage() {
    const [isHydrated, setIsHydrated] = useState(false);
    const [businessId, setBusinessId] = useState(1);
    const [loading, setLoading] = useState(true);
    const [data, setData] = useState(null);

    useEffect(() => {
        setIsHydrated(true);
        initBusiness();
    }, []);

    async function initBusiness() {
        try {
            // Simulate fetch
            // const initRes = await fetch("/api/init");
            // const initData = await initRes.json();
            // const bId = initData.business?.id || 1;
            setBusinessId(1);
        } catch (error) {
            console.error(error);
            toast.error("Failed to load compliance data");
        } finally {
            setLoading(false);
        }
    }

    if (!isHydrated || loading) {
        return <DetailPageSkeleton />;
    }

    return (
        <div className="flex flex-col gap-6">
            <ComplianceDashboard
                businessId={businessId}
                data={data}
                onRefresh={() => initBusiness()}
            />
        </div>
    );
}
