import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "@/contexts/AuthContext";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";

/**
 * Protects dashboard routes:
 *   1. If not signed in  → /sign-in
 *   2. If signed in but onboarding not done → /onboarding
 *   3. If onboarding done → render children (dashboard)
 *
 * The /onboarding route itself is excluded from the onboarding check
 * so users don't end up in a redirect loop.
 */
export function ProtectedRoute({ children }) {
    const { isLoaded, isSignedIn } = useAuth();
    const { loading, complete, error, statusMessage, refetch } = useOnboardingStatus();
    const location = useLocation();

    const isOnboardingRoute = location.pathname === "/onboarding";
    const isInviteRoute = location.pathname.startsWith("/auth/invite/");

    // ── 1. Auth not yet loaded ────────────────────────────────────────────────
    if (!isLoaded) {
        return <Spinner />;
    }

    // ── 2. Not signed in → login page ─────────────────────────────────────────
    if (!isSignedIn) {
        return <Navigate to="/auth/sign-in" state={{ from: location }} replace />;
    }

    // ── 3. Waiting for onboarding status from backend ──────────────────────────
    if (loading) {
        return <Spinner />;
    }

    if (error && !isOnboardingRoute && !isInviteRoute) {
        return <StatusError message={statusMessage} onRetry={refetch} />;
    }

    // ── 4. Onboarding not complete → send to /onboarding ──────────────────────
    if (!complete && !isOnboardingRoute && !isInviteRoute) {
        return <Navigate to="/onboarding" replace />;
    }

    // ── 5. Already complete but on /onboarding → send to dashboard ────────────
    if (complete && isOnboardingRoute) {
        return <Navigate to="/dashboard" replace />;
    }

    return children;
}

function Spinner() {
    return (
        <div className="flex min-h-screen bg-black p-6">
            <div className="mx-auto w-full max-w-[1200px] space-y-6 animate-pulse">
                <div className="h-10 w-56 rounded-lg bg-[#1C1C1C]" />
                <div className="grid gap-4 md:grid-cols-4">
                    {[...Array(4)].map((_, i) => (
                        <div key={i} className="h-28 rounded-xl bg-[#161616] border border-[#222222]" />
                    ))}
                </div>
                <div className="h-72 rounded-xl bg-[#161616] border border-[#222222]" />
            </div>
        </div>
    );
}

function StatusError({ message, onRetry }) {
    return (
        <div className="flex min-h-screen items-center justify-center bg-black p-4">
            <div className="max-w-md rounded-2xl border border-[#2A2A2A] bg-[#111111] p-6 text-center">
                <h1 className="mb-2 text-xl font-bold text-white">Workspace check failed</h1>
                <p className="mb-5 text-sm leading-6 text-[#A0A0A0]">
                    {message || "MoneyOps could not verify your workspace yet."}
                </p>
                <button type="button" className="mo-btn-primary" onClick={onRetry}>
                    Retry
                </button>
            </div>
        </div>
    );
}
