import { createContext, useContext, useEffect, useState, useCallback } from "react";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import { api } from "@/lib/api";
import { toast } from "sonner";

const SettingsContext = createContext(null);

function createDefaultSettings() {
    return {
        profile: null,
        business: null,
        notifications: {
            invoiceDue: true,
            paymentReceived: true,
            clientUpdates: false,
            weeklyReport: true,
            systemAlerts: true,
        },
        security: {
            clerkManagedAuth: true,
            teamSecurityCodeConfigured: false,
            deleteRequiresTeamActionCode: true,
        },
        permissions: {
            canEditBusiness: false,
            canDeleteAccount: false,
        },
    };
}

export function SettingsProvider({ children }) {
    const { userId, orgId, complete } = useOnboardingStatus();

    const [settings, setSettings] = useState(null);
    const [loading, setLoading] = useState(true);
    const [savingBySection, setSavingBySection] = useState({});

    const [profileDraft, setProfileDraft] = useState(null);
    const [businessDraft, setBusinessDraft] = useState(null);
    const [notificationsDraft, setNotificationsDraft] = useState(null);

    const fetchSettings = useCallback(async () => {
        if (!userId || !orgId || !complete) return;
        try {
            const res = await api.get("/api/settings", {
                headers: {
                    "X-User-Id": userId,
                    "X-Org-Id": orgId,
                },
            });
            const payload = res.data;
            const data = payload?.data ?? payload;
            setSettings(data);
            setProfileDraft(data.profile ? { ...data.profile } : null);
            setBusinessDraft(data.business ? { ...data.business } : null);
            setNotificationsDraft(data.notifications ? { ...data.notifications } : null);
        } catch (err) {
            // Background load must not surface a global error toast.
            console.warn("Failed to load settings:", err);
            const fallback = createDefaultSettings();
            setSettings(fallback);
            setProfileDraft(null);
            setBusinessDraft(null);
            setNotificationsDraft(null);
        } finally {
            setLoading(false);
        }
    }, [userId, orgId, complete]);

    useEffect(() => {
        if (complete) {
            fetchSettings();
        }
    }, [complete, fetchSettings]);

    const updateSettings = useCallback(async (section) => {
        if (!userId || !orgId) return;
        setSavingBySection((prev) => ({ ...prev, [section]: true }));
        try {
            let body = { section };
            if (section === "profile") body.profile = profileDraft;
            if (section === "business") body.business = businessDraft;
            if (section === "notifications") body.notifications = notificationsDraft;

            const res = await api.put("/api/settings", body, {
                headers: {
                    "X-User-Id": userId,
                    "X-Org-Id": orgId,
                },
            });
            const payload = res.data;
            const data = payload?.data ?? payload;
            setSettings(data);
            setProfileDraft(data.profile ? { ...data.profile } : null);
            setBusinessDraft(data.business ? { ...data.business } : null);
            setNotificationsDraft(data.notifications ? { ...data.notifications } : null);
            toast.success(`${section.charAt(0).toUpperCase() + section.slice(1)} settings saved`);
        } catch (err) {
            toast.error(err.message);
            throw err;
        } finally {
            setSavingBySection((prev) => ({ ...prev, [section]: false }));
        }
    }, [userId, orgId, profileDraft, businessDraft, notificationsDraft]);

    return (
        <SettingsContext.Provider
            value={{
                settings,
                loading,
                savingBySection,
                refreshSettings: fetchSettings,
                profileDraft,
                setProfileDraft,
                businessDraft,
                setBusinessDraft,
                notificationsDraft,
                setNotificationsDraft,
                updateSettings,
            }}
        >
            {children}
        </SettingsContext.Provider>
    );
}

export function useSettings() {
    const context = useContext(SettingsContext);
    if (!context) {
        throw new Error("useSettings must be used within a SettingsProvider");
    }
    return context;
}
