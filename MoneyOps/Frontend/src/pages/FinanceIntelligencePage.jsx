import { useEffect, useState } from "react";
import { FinanceIntelligenceDashboard } from "@/components/FinanceIntelligenceDashboard";
import { DashboardSkeleton } from "@/components/ui/PageSkeletons";
import { toast } from "sonner";
import { Loader2 } from "lucide-react";

export default function FinanceIntelligencePage() {
    const [isHydrated, setIsHydrated] = useState(false);
    const [businessId, setBusinessId] = useState(1);
    const [loading, setLoading] = useState(true);

    useEffect(() => {
        setIsHydrated(true);
        initBusiness();
    }, []);

    async function initBusiness() {
        try {
            setBusinessId(1);
        } catch (error) {
            console.error(error);
            toast.error("Failed to initialize");
        } finally {
            setLoading(false);
        }
    }

    if (!isHydrated || loading) {
        return <DashboardSkeleton />;
    }

    return (
        <div className="flex flex-col gap-6">
            <FinanceIntelligenceDashboard businessId={businessId} />
        </div>
    );
}
