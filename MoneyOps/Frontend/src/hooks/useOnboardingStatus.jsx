import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { useUser } from "@/contexts/AuthContext";

const OnboardingContext = createContext(null);

export function OnboardingProvider({ children }) {
    const { user, isLoaded } = useUser();

    const cachedComplete = Boolean(user?.id && user?.orgId);
    const [loading, setLoading] = useState(!cachedComplete);
    const [complete, setComplete] = useState(cachedComplete);
    const [userId, setUserId] = useState(user?.id ?? null);
    const [orgId, setOrgId] = useState(user?.orgId ?? null);

    const check = async ({ background = false } = {}) => {
        if (!isLoaded || !user) {
            setLoading(false);
            setComplete(false);
            setUserId(null);
            setOrgId(null);
            return;
        }
        const hasLocalWorkspace = Boolean(user.id && user.orgId);
        if (hasLocalWorkspace) {
            setComplete(true);
            setUserId(user.id);
            setOrgId(user.orgId);
            setLoading(false);
        } else if (!background) {
            setLoading(true);
        }

        try {
            const json = await api.get("/api/onboarding/status", { userId: user.id });
            const body = json.data ?? json;
            const data = body.data ?? body;
            setComplete(data.onboardingComplete ?? false);
            setUserId(data.userId ?? user.id ?? null);
            setOrgId(data.orgId ?? user.orgId ?? null);
        } catch (err) {
            console.error("Onboarding status check failed:", err);
            if (!hasLocalWorkspace) {
                setComplete(false);
            }
        } finally {
            setLoading(false);
        }
    };

    useEffect(() => {
        if (isLoaded) {
            check({ background: Boolean(user?.id && user?.orgId) });
        }
    }, [isLoaded, user?.id, user?.orgId]);

    return (
        <OnboardingContext.Provider value={{ loading, complete, userId, orgId, refetch: () => check({ background: false }) }}>
            {children}
        </OnboardingContext.Provider>
    );
}

export function useOnboardingStatus() {
    const context = useContext(OnboardingContext);
    if (!context) {
        throw new Error("useOnboardingStatus must be used within an OnboardingProvider");
    }
    return context;
}
