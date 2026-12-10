import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Building2, Users, CheckCircle2, FileCheck2, Sparkles } from "lucide-react";
import { toast } from "sonner";
import { api } from "@/lib/api";
import { useAuth, useUser } from "@/contexts/AuthContext";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";

import { BusinessInfoStep } from "@/components/onboarding/BusinessInfoStep";
import { RegulatoryInfoStep } from "@/components/onboarding/RegulatoryInfoStep";
import { BusinessContextStep } from "@/components/onboarding/BusinessContextStep";
import { InviteCodeStep } from "@/components/onboarding/InviteCodeStep";

const STEP_SEQUENCES = {
    "new-business": ["business-info", "regulatory", "context"],
    "join-business": ["invite"],
};

const STEP_META = {
    "business-info": { label: "Business Profile", icon: Building2 },
    regulatory: { label: "Tax & Regulatory", icon: FileCheck2 },
    context: { label: "AI Context", icon: Sparkles },
    invite: { label: "Team Invite Code", icon: Users },
};

export default function OnboardingPage() {
    const navigate = useNavigate();
    const { user } = useUser();
    const { refreshUser } = useAuth();
    const { refetch: refetchOnboarding } = useOnboardingStatus();
    const [mode, setMode] = useState("choose");
    const [currentStep, setCurrentStep] = useState("welcome");
    const [formData, setFormData] = useState({});
    const [loading, setLoading] = useState(false);

    const steps = STEP_SEQUENCES[mode] ?? [];
    const currentStepIndex = steps.indexOf(currentStep);
    const progress = steps.length ? ((currentStepIndex + 1) / steps.length) * 100 : 0;

    const handleModeSelect = (selectedMode) => {
        setMode(selectedMode);
        setCurrentStep(STEP_SEQUENCES[selectedMode][0]);
    };

    const handleNext = (stepData) => {
        const updatedData = { ...formData, ...stepData };
        setFormData(updatedData);
        const nextIndex = currentStepIndex + 1;
        if (nextIndex < steps.length) {
            setCurrentStep(steps[nextIndex]);
        } else {
            handleSubmit(updatedData);
        }
    };

    const handleBack = () => {
        if (currentStepIndex > 0) {
            setCurrentStep(steps[currentStepIndex - 1]);
        } else {
            setMode("choose");
            setCurrentStep("welcome");
        }
    };

    const handleSubmit = async (finalData) => {
        setLoading(true);
        try {
            const payload = {
                ...finalData,
                userId: user?.id,
                email: user?.primaryEmailAddress?.emailAddress,
                name: user?.fullName || user?.firstName,
            };

            const endpoint = mode === "new-business"
                ? "/api/onboarding/create-business"
                : "/api/onboarding/join-business";
            await api.post(endpoint, payload);
            await refreshUser();
            await refetchOnboarding();
            toast.success("Onboarding completed! Redirecting to dashboard.");
            setTimeout(() => { navigate("/dashboard", { replace: true }); }, 800);
        } catch (error) {
            console.error("Onboarding error:", error);
            const rawMessage = error?.response?.data?.message || error?.message || "";
            const looksUnexpected = /(exception|constraint|duplicate key|sql|internal error|java\.|org\.|status=5\d\d)/i.test(rawMessage);
            const message = looksUnexpected || !rawMessage
                ? "We couldn't save those details. Check your GSTIN, PAN, and email, then try again."
                : rawMessage;
            toast.error(message);
        } finally {
            setLoading(false);
        }
    };

    if (currentStep === "welcome") {
        return (
            <div className="min-h-screen flex items-center justify-center p-4" style={{ backgroundColor: "#000000" }}>
                <div className="w-full max-w-4xl">
                    <div className="text-center mb-10">
                        <div className="inline-flex items-center gap-2 mb-3">
                            <div className="h-8 w-8 rounded-lg flex items-center justify-center" style={{ backgroundColor: "#4CBB17" }}>
                                <span className="text-black font-bold text-sm">M</span>
                            </div>
                            <span className="text-2xl font-bold text-white">MoneyOps</span>
                        </div>
                        <h1 className="text-4xl font-bold text-white mb-3">Welcome to MoneyOps!</h1>
                        <p className="text-[#A0A0A0] text-lg">Let's get you set up. Choose an option to continue.</p>
                    </div>

                    <div className="grid gap-6 md:grid-cols-2">
                        {[
                            {
                                mode: "new-business",
                                icon: Building2,
                                title: "Create New Business",
                                desc: "Set up a new business account with your details",
                            },
                            {
                                mode: "join-business",
                                icon: Users,
                                title: "Join Existing Business",
                                desc: "Enter an invite code to join your team",
                            },
                        ].map(({ mode: m, icon: Icon, title, desc }) => (
                            <button
                                key={m}
                                type="button"
                                onClick={() => handleModeSelect(m)}
                                className="group flex flex-col items-center gap-4 p-8 rounded-2xl text-center transition-all duration-200 hover:scale-105"
                                style={{ backgroundColor: "#111111", border: "1px solid #2A2A2A" }}
                                onMouseEnter={(e) => { e.currentTarget.style.borderColor = "#4CBB17"; e.currentTarget.style.boxShadow = "0 0 20px #4CBB1715"; }}
                                onMouseLeave={(e) => { e.currentTarget.style.borderColor = "#2A2A2A"; e.currentTarget.style.boxShadow = "none"; }}
                            >
                                <div className="h-20 w-20 rounded-2xl flex items-center justify-center group-hover:scale-110 transition-transform" style={{ backgroundColor: "#4CBB1715" }}>
                                    <Icon className="h-10 w-10 text-[#4CBB17]" />
                                </div>
                                <div>
                                    <div className="font-bold text-xl text-white mb-1">{title}</div>
                                    <div className="text-sm text-[#A0A0A0]">{desc}</div>
                                </div>
                            </button>
                        ))}
                    </div>
                </div>
            </div>
        );
    }

    return (
        <div className="min-h-screen dark flex items-center justify-center p-4" style={{ backgroundColor: "#000000" }}>
            <div className="w-full max-w-3xl rounded-2xl p-8" style={{ backgroundColor: "#111111", border: "1px solid #2A2A2A" }}>
                <div className="flex items-center justify-between mb-4">
                    <h2 className="text-xl font-bold text-white">
                        {mode === "new-business" ? "Business Onboarding" : "Join Business"}
                    </h2>
                    <button
                        className="text-sm text-[#A0A0A0] hover:text-[#4CBB17] transition-colors disabled:opacity-40"
                        onClick={handleBack}
                        disabled={loading}
                    >
                        ← Back
                    </button>
                </div>

                {/* Interactive Step Tabs */}
                <div className="mb-6">
                    <div className={`grid gap-2 mb-3 ${steps.length > 1 ? "sm:grid-cols-3" : "grid-cols-1"}`}>
                        {steps.map((stepId, idx) => {
                            const meta = STEP_META[stepId] || { label: stepId, icon: Building2 };
                            const Icon = meta.icon;
                            const isCompleted = idx < currentStepIndex;
                            const isActive = idx === currentStepIndex;
                            return (
                                <button
                                    key={stepId}
                                    type="button"
                                    disabled={idx > currentStepIndex || loading}
                                    onClick={() => idx < currentStepIndex && setCurrentStep(stepId)}
                                    className={`flex items-center gap-2.5 rounded-xl border px-3 py-2.5 text-left text-xs transition-all ${
                                        isActive
                                            ? "border-[#4CBB17] bg-[#4CBB1715] text-white"
                                            : isCompleted
                                                ? "border-[#4CBB1740] bg-[#161B15] text-[#4CBB17] hover:bg-[#1C231B]"
                                                : "border-[#242424] bg-[#151515] text-[#777] cursor-not-allowed"
                                    }`}
                                >
                                    {isCompleted ? (
                                        <CheckCircle2 className="h-4 w-4 text-[#4CBB17] shrink-0" />
                                    ) : (
                                        <Icon className={`h-4 w-4 shrink-0 ${isActive ? "text-[#4CBB17]" : "text-[#666]"}`} />
                                    )}
                                    <div>
                                        <p className="text-[10px] uppercase tracking-wider opacity-70">Step {idx + 1}</p>
                                        <p className="font-semibold">{meta.label}</p>
                                    </div>
                                </button>
                            );
                        })}
                    </div>
                    <div className="h-1 w-full rounded-full bg-[#242424]">
                        <div
                            className="h-full rounded-full transition-all duration-300"
                            style={{ width: `${progress}%`, backgroundColor: "#4CBB17" }}
                        />
                    </div>
                </div>

                {currentStep === "business-info" && (
                    <BusinessInfoStep initialData={formData} onNext={handleNext} loading={loading} />
                )}
                {currentStep === "regulatory" && (
                    <RegulatoryInfoStep initialData={formData} onNext={handleNext} onBack={handleBack} loading={loading} />
                )}
                {currentStep === "context" && (
                    <BusinessContextStep initialData={formData} onNext={handleNext} onBack={handleBack} loading={loading} />
                )}
                {currentStep === "invite" && (
                    <InviteCodeStep onNext={handleNext} loading={loading} />
                )}
            </div>
        </div>
    );
}
