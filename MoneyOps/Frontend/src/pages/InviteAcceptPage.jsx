import { useEffect, useRef, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useUser } from "@/contexts/AuthContext";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import { Loader2 } from "lucide-react";

export default function InviteAcceptPage() {
    const { token } = useParams();
    const navigate = useNavigate();
    const { isLoaded, isSignedIn, user, applySession } = useUser();
    const { userId: internalUserId, refetch: refetchOnboarding, loading: statusLoading } = useOnboardingStatus();
    const [status, setStatus] = useState("processing");
    const [errorMsg, setErrorMsg] = useState("");
    const acceptedRef = useRef(false);

    useEffect(() => {
        if (!isLoaded) return;

        if (!isSignedIn) {
            toast.info("Please sign in to accept the invitation");
            navigate("/auth/sign-up");
            return;
        }

        const effectiveUserId = internalUserId || user?.id;
        if (statusLoading || !effectiveUserId || acceptedRef.current) return;
        acceptedRef.current = true;

        const handleAccept = async () => {
            try {
                const response = await api.post(`/api/teams/accept/${token}`);
                const session = response?.data?.data ?? response?.data;
                const applied = applySession(session);
                if (!applied.success) {
                    throw new Error(applied.error);
                }
                api.invalidateCache("/api/onboarding/status");
                await refetchOnboarding();

                toast.success("You've joined the organization.");
                navigate("/team");
                
            } catch (err) {
                const message = err?.message || "We couldn't accept that invitation. It may have expired.";
                setStatus("error");
                setErrorMsg(message);
                toast.error(message);
            }
        };

        handleAccept();
    }, [isLoaded, isSignedIn, token, navigate, statusLoading, internalUserId, user?.id, applySession, refetchOnboarding]);

    if (!isLoaded || statusLoading) {
        return (
            <div className="flex flex-col items-center justify-center min-h-screen bg-black">
               <Loader2 className="h-8 w-8 animate-spin text-[#4CBB17]" />
               <p className="mt-4 text-[#A0A0A0]">Loading...</p>
            </div>
        );
    }

    if (status === "error") {
        return (
            <div className="flex flex-col items-center justify-center min-h-screen bg-black p-4">
                <div className="mo-card max-w-md w-full text-center">
                    <h2 className="text-xl font-bold text-red-500 mb-2">Invalid Invite</h2>
                    <p className="text-[#A0A0A0] mb-6">{errorMsg}</p>
                    <button onClick={() => navigate("/dashboard")} className="mo-btn-primary w-full justify-center">Go to Dashboard</button>
                </div>
            </div>
        );
    }

    return (
        <div className="flex flex-col items-center justify-center min-h-screen bg-black">
           <Loader2 className="h-8 w-8 animate-spin text-[#4CBB17]" />
           <p className="mt-4 text-[#A0A0A0]">Accepting invitation...</p>
        </div>
    );
}
