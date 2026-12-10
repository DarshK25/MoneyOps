import { useState, useCallback, useEffect, useRef } from "react";
import { useUser } from "@/contexts/AuthContext";
import { authClient } from "@/lib/auth";
import { Button } from "@/components/ui/button";
import { X, Phone, PhoneOff } from "lucide-react";
import { toast } from "sonner";
import {
    LiveKitRoom,
    RoomAudioRenderer,
    useConnectionState,
    useRoomContext,
    ConnectionState,
} from "@livekit/components-react";
import "@livekit/components-styles";
import { AIVoiceInput } from "@/components/ui/ai-voice-input";
import { motion, AnimatePresence } from "framer-motion";
import { useVoiceEvents } from "@/hooks/useVoiceEvents";
import { useOnboardingStatus } from "@/hooks/useOnboardingStatus";
import ClientInputDialog from "./ClientInputDialog";
import { saveVoiceSession } from "@/lib/agentWorkspaceStorage";
import { api } from "@/lib/api";

export function VoiceCallAgent({ agentType = "orchestrator" }) {
    const { user, isLoaded } = useUser();
    const { userId: internalUserId, orgId: internalOrgId, loading: onboardingLoading } = useOnboardingStatus();
    const [isVisible, setIsVisible] = useState(true);
    const [token, setToken] = useState("");
    const [url, setUrl] = useState("");
    const [isConnect, setIsConnect] = useState(false);
    const [isProcessing, setIsProcessing] = useState(false);
    const [activeDialog, setActiveDialog] = useState(null);
    const [activeClientPicker, setActiveClientPicker] = useState(null);
    const transcriptRef = useRef([]);
    const sessionMetaRef = useRef(null);
    const actionLogRef = useRef([]);
    const storageScope = `${internalOrgId || "org"}:${internalUserId || user?.id || "user"}`;

    const handleClientPick = async (client) => {
        if (!activeClientPicker?.session_id) return;
        try {
            const response = await api.post("/api/v1/voice/dialog-response", {
                session_id: activeClientPicker.session_id,
                dialog_id: "invoice_preview_form",
                fields: { client_name: client.name, client_id: client.id },
            });
            const data = response?.data?.data ?? response?.data ?? response;
            if (data?.ui_event) {
                window.dispatchEvent(new CustomEvent("voice:open_client_picker", { detail: null }));
                window.dispatchEvent(new CustomEvent("voice:manual_ui_event", { detail: data.ui_event }));
            }
            setActiveClientPicker(null);
        } catch (error) {
            console.error("Failed to select client", error);
            toast.error("Failed to select client");
        }
    };

    const waitForVoiceService = useCallback(async () => {
        const configuredBase = (import.meta.env.VITE_VOICE_SERVICE_URL || "").replace(/\/$/, "");
        const isLocal =
            typeof window !== "undefined" &&
            (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");
        // Prefer same-origin Vercel proxy in production (eliminates CORS failures on cold/warm probes);
        // fall back to direct health URL if running locally or configured explicitly.
        const candidateUrls = isLocal && configuredBase
            ? [`${configuredBase}/health/live`, `${configuredBase}/health`]
            : [
                "/voice-health/live",
                configuredBase ? `${configuredBase}/health/live` : "https://moneyops-voice-service.onrender.com/health/live",
            ];
        const deadline = Date.now() + 75000; // 75 seconds timeout for Render free-tier cold start
        let elapsedSeconds = 0;

        while (Date.now() < deadline) {
            for (const healthUrl of candidateUrls) {
                const controller = new AbortController();
                const requestTimeout = setTimeout(() => controller.abort(), 8000);
                try {
                    const response = await fetch(healthUrl, {
                        signal: controller.signal,
                        cache: "no-store",
                    });
                    clearTimeout(requestTimeout);
                    if (response.ok) {
                        return true;
                    }
                } catch {
                    clearTimeout(requestTimeout);
                }
            }

            elapsedSeconds += 2;
            toast.loading(`Waking voice service… ${elapsedSeconds}s (free tier cold start)`, {
                id: "voice-service-wake",
                duration: Infinity,
            });

            await new Promise((resolve) => setTimeout(resolve, 2000));
        }
        return false;
    }, []);

    const startCall = async () => {
        if (!user?.id) {
            toast.error("Please sign in to start a voice call.");
            return;
        }
        if (onboardingLoading || !internalUserId || !internalOrgId) {
            toast.error("Voice agent is waiting for your workspace context. Please try again in a moment.");
            return;
        }
        setIsProcessing(true);
        const wakeToastId = "voice-service-wake";
        toast.loading("Waking the voice service. Free instances can take up to a minute.", {
            id: wakeToastId,
            duration: Infinity,
        });
        try {
            const isReady = await waitForVoiceService();
            if (!isReady) {
                toast.error("Voice service is still warming up. Please tap Call again in a few seconds.", {
                    id: wakeToastId,
                    duration: 8000,
                });
                setIsProcessing(false);
                setIsConnect(false);
                return;
            }
            toast.success("Voice service ready! Connecting call…", { id: wakeToastId, duration: 2500 });

            const userId = internalUserId;
            const sessionToken = await authClient.getToken();
            const orgId = internalOrgId;
            const metadata = JSON.stringify({
                user_id: userId,
                org_id: orgId,
                user_name: user.fullName || user.username || "User",
                auth_token: sessionToken || "",
            });
            const data = await api.get("/api/v1/voice/token", { user_id: userId, org_id: orgId, metadata });
            const body = data?.data || data;
            if (!body.token || !body.url) throw new Error("Invalid token response: missing token or url");
            sessionMetaRef.current = {
                id: `voice-${Date.now()}`,
                startedAt: new Date().toISOString(),
            };
            transcriptRef.current = [];
            actionLogRef.current = [];
            setToken(body.token);
            setUrl(body.url);
            setIsConnect(true);
            setIsProcessing(false);
        } catch (error) {
            console.error("Failed to start call:", error);
            toast.error(error?.message || "We couldn't start the voice agent. Please try again.");
            setIsProcessing(false);
            setIsConnect(false);
        }
    };

    const disconnect = useCallback(() => {
        const sessionMeta = sessionMetaRef.current;
        if (sessionMeta && (transcriptRef.current.length || actionLogRef.current.length)) {
            const firstUserLine = transcriptRef.current.find((entry) => entry.role === "user")?.text;
            const firstAgentLine = transcriptRef.current.find((entry) => entry.role === "agent")?.text;
            saveVoiceSession(storageScope, {
                id: sessionMeta.id,
                startedAt: sessionMeta.startedAt,
                endedAt: new Date().toISOString(),
                agentType,
                summary: firstUserLine || firstAgentLine || "Voice session",
                transcript: transcriptRef.current.slice(-40),
                actions: actionLogRef.current.slice(-20),
            });
        }
        sessionMetaRef.current = null;
        transcriptRef.current = [];
        actionLogRef.current = [];
        setIsConnect(false);
        setToken("");
        setIsProcessing(false);
        setActiveDialog(null);
        setActiveClientPicker(null);
    }, [agentType, storageScope]);

    useEffect(() => {
        const handleOpenDialog = (e) => setActiveDialog(e.detail);
        const handleOpenClientPicker = (e) => setActiveClientPicker(e.detail);
        const handleAgentAction = (e) => {
            if (!e?.detail) return;
            actionLogRef.current = [...actionLogRef.current, e.detail].slice(-20);
        };
        window.addEventListener("voice:open_input_dialog", handleOpenDialog);
        window.addEventListener("voice:open_client_picker", handleOpenClientPicker);
        window.addEventListener("voice:agent-action", handleAgentAction);
        return () => {
            window.removeEventListener("voice:open_input_dialog", handleOpenDialog);
            window.removeEventListener("voice:open_client_picker", handleOpenClientPicker);
            window.removeEventListener("voice:agent-action", handleAgentAction);
        };
    }, []);

    // Collapsed pill button when hidden
    if (!isVisible) {
        return (
            <motion.button
                initial={{ scale: 0, opacity: 0 }}
                animate={{ scale: 1, opacity: 1 }}
                exit={{ scale: 0, opacity: 0 }}
                className="fixed bottom-6 right-6 rounded-full h-14 w-14 shadow-2xl z-50 flex items-center justify-center transition-all hover:scale-105"
                style={{ backgroundColor: "#4CBB17", color: "#000", boxShadow: "0 0 24px rgba(0,255,178,0.4)" }}
                onClick={() => setIsVisible(true)}
                aria-label="Open Voice Agent"
            >
                <Phone className="h-6 w-6" />
            </motion.button>
        );
    }

    return (
        <AnimatePresence>
            <motion.div
                key="voice-panel"
                initial={{ opacity: 0, y: 24, scale: 0.96 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: 24, scale: 0.96 }}
                transition={{ type: "spring", bounce: 0.2, duration: 0.4 }}
                className="fixed bottom-4 right-4 sm:bottom-6 sm:right-6 w-[min(calc(100vw-2rem),300px)] shadow-2xl z-50 rounded-2xl overflow-hidden"
                style={{
                    backgroundColor: "var(--voice-bg, #111111)",
                    border: "1px solid rgba(255,255,255,0.1)",
                    backdropFilter: "blur(20px)",
                    boxShadow: isConnect
                        ? "0 0 0 1px rgba(0,255,178,0.25), 0 20px 60px rgba(0,0,0,0.5), 0 0 40px rgba(0,255,178,0.08)"
                        : "0 20px 60px rgba(0,0,0,0.5)",
                }}
            >
                {/* Header */}
                <div
                    className="flex items-center justify-between px-4 py-3"
                    style={{ borderBottom: "1px solid rgba(255,255,255,0.07)" }}
                >
                    <div className="flex items-center gap-2">
                        {/* Live indicator */}
                        {isConnect ? (
                            <span className="relative flex h-2 w-2">
                                <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-[#4CBB17] opacity-75" />
                                <span className="relative inline-flex rounded-full h-2 w-2 bg-[#4CBB17]" />
                            </span>
                        ) : (
                            <span className="h-2 w-2 rounded-full bg-white/20" />
                        )}
                        <span className="text-sm font-semibold text-white">Voice Agent</span>
                        <span
                            className="text-xs px-1.5 py-0.5 rounded-md font-medium"
                            style={{ backgroundColor: "rgba(255,255,255,0.07)", color: "rgba(255,255,255,0.4)" }}
                        >
                            {agentType}
                        </span>
                    </div>
                    <button
                        className="p-1 rounded-lg transition-colors"
                        style={{ color: "rgba(255,255,255,0.3)" }}
                        onMouseEnter={e => e.currentTarget.style.color = "#fff"}
                        onMouseLeave={e => e.currentTarget.style.color = "rgba(255,255,255,0.3)"}
                        onClick={() => setIsVisible(false)}
                        aria-label="Minimise voice agent"
                    >
                        <X className="h-4 w-4" />
                    </button>
                </div>

                {/* Body */}
                <div className="p-5">
                    {token ? (
                        <LiveKitRoom
                            token={token}
                            serverUrl={url}
                            connect={isConnect}
                            audio={true}
                            video={false}
                            onDisconnected={disconnect}
                            data-lk-theme="default"
                            style={{ height: "100%" }}
                        >
                            <AgentContent
                                onDisconnect={disconnect}
                                onTranscriptChange={(entries) => {
                                    transcriptRef.current = entries;
                                }}
                            />
                            <RoomAudioRenderer />
                        </LiveKitRoom>
                    ) : (
                        /* Idle / pre-connect state */
                        <div className="flex flex-col items-center gap-5 py-2">
                            <AIVoiceInput
                                isActive={false}
                                isConnecting={isProcessing}
                                onToggle={isLoaded && user?.id && !onboardingLoading ? startCall : undefined}
                            />
                            {(!isLoaded || !user?.id) && (
                                <p className="text-xs text-center" style={{ color: "rgba(255,255,255,0.3)" }}>
                                    Sign in to start a voice session
                                </p>
                            )}
                        </div>
                    )}

                    {activeClientPicker && (
                        <div
                            className="mt-4 rounded-xl border border-white/10 p-3"
                            style={{ backgroundColor: "rgba(255,255,255,0.03)" }}
                        >
                            <p className="text-sm font-semibold text-white">{activeClientPicker.title || "Select Client"}</p>
                            <p className="text-xs mt-1 mb-3" style={{ color: "rgba(255,255,255,0.55)" }}>
                                {activeClientPicker.message || "Choose a client or keep speaking."}
                            </p>
                            <div className="max-h-40 overflow-y-auto flex flex-col gap-2">
                                {(activeClientPicker.clients || []).map((client) => (
                                    <button
                                        key={client.id}
                                        className="w-full text-left rounded-lg px-3 py-2 text-sm transition-colors"
                                        style={{
                                            backgroundColor: "rgba(255,255,255,0.05)",
                                            color: "#fff",
                                            border: "1px solid rgba(255,255,255,0.08)",
                                        }}
                                        onClick={() => handleClientPick(client)}
                                    >
                                        {client.name}
                                    </button>
                                ))}
                            </div>
                        </div>
                    )}
                </div>

            </motion.div>
            
            <AnimatePresence>
                {activeDialog && (
                    <ClientInputDialog 
                        dialog={activeDialog}
                        onSubmit={(result) => {
                            toast.success(result?.message || "Details saved.");
                            setActiveClientPicker(null);
                        }}
                        onClose={() => setActiveDialog(null)}
                    />
                )}
            </AnimatePresence>
        </AnimatePresence>
    );
}

function AgentContent({ onDisconnect, onTranscriptChange }) {
    useVoiceEvents();
    const { state } = useConnectionState();
    const isConnected = state === ConnectionState.Connected;
    const isConnecting = state === ConnectionState.Connecting;
    const isDisconnected = state === ConnectionState.Disconnected || state === ConnectionState.Reconnecting;
    const [connectionTimedOut, setConnectionTimedOut] = useState(false);

    useEffect(() => {
        if (isConnected) {
            setConnectionTimedOut(false);
            return undefined;
        }
        const timer = setTimeout(() => setConnectionTimedOut(true), 25000);
        return () => clearTimeout(timer);
    }, [isConnected]);

    // ── Transcript feed ─────────────────────────────────────
    const room = useRoomContext();
    const [transcript, setTranscript] = useState([]);
    const transcriptEndRef = useRef(null);

    useEffect(() => {
        if (!room) return;
        const handler = (segments, participant) => {
            const finalSegments = segments.filter(s => s.final && s.text?.trim());
            if (!finalSegments.length) return;
            // Local participant = user speech; remote/agent = agent speech
            const isUserSpeech = participant?.isLocal === true;
            setTranscript(prev => {
                const next = [
                ...prev.slice(-20), // keep last 20 lines to avoid overflow
                ...finalSegments.map(s => ({
                    id: s.id,
                    role: isUserSpeech ? "user" : "agent",
                    text: s.text.trim(),
                    timestamp: new Date().toISOString(),
                }))
                ];
                onTranscriptChange?.(next);
                return next;
            });
        };
        room.on("transcriptionReceived", handler);
        return () => room.off("transcriptionReceived", handler);
    }, [room]);

    useEffect(() => {
        const speakManualResponse = (event) => {
            const responseText = event?.detail?.responseText?.trim();
            if (!responseText) return;

            setTranscript((prev) => {
                const next = [
                    ...prev.slice(-20),
                    {
                    id: `manual-${Date.now()}`,
                    role: "agent",
                    text: responseText,
                    timestamp: new Date().toISOString(),
                    },
                ];
                onTranscriptChange?.(next);
                return next;
            });

            if (typeof window !== "undefined" && "speechSynthesis" in window) {
                window.speechSynthesis.cancel();
                const utterance = new SpeechSynthesisUtterance(responseText);
                utterance.rate = 1;
                utterance.pitch = 1;
                utterance.volume = 1;
                window.speechSynthesis.speak(utterance);
            }
        };

        window.addEventListener("voice:manual_agent_response", speakManualResponse);
        return () => window.removeEventListener("voice:manual_agent_response", speakManualResponse);
    }, []);

    // Auto-scroll transcript to bottom
    useEffect(() => {
        transcriptEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }, [transcript]);

    // Single exclusive status label
    const statusLabel = connectionTimedOut && !isConnected
        ? { text: "Connection is taking longer than expected", color: "#CD1C18" }
        : isConnecting
            ? { text: "Connecting to room…", color: "#FFB300" }
            : isConnected
                ? { text: "Connected · Listening", color: "#4CBB17" }
                : isDisconnected
                    ? { text: "Disconnected", color: "#CD1C18" }
                    : null;

    return (
        <div className="flex flex-col gap-3">
            {/* ── Status — exactly one label at a time ── */}
            <div className="text-center h-5">
                {statusLabel && (
                    <p
                        className={isConnecting ? "text-xs animate-pulse" : "text-xs"}
                        style={{ color: statusLabel.color }}
                    >
                        {statusLabel.text}
                    </p>
                )}
            </div>

            {/* Voice visualizer */}
            <AIVoiceInput
                isActive={isConnected}
                isConnecting={isConnecting}
                onToggle={onDisconnect}
            />

            {connectionTimedOut && !isConnected && (
                <div className="mx-3 rounded-xl border border-[#CD1C1840] bg-[#CD1C1810] px-3 py-2 text-center">
                    <p className="text-[10px] leading-relaxed text-[#FCA5A5]">
                        The room did not connect. This is usually a cold start — reset the call and try again.
                    </p>
                    <button
                        type="button"
                        onClick={onDisconnect}
                        className="mt-2 rounded-lg border border-[#CD1C1850] px-3 py-1 text-[10px] font-medium text-[#FCA5A5] hover:bg-[#CD1C1815]"
                    >
                        Reset call
                    </button>
                </div>
            )}

            {/* ── Transcript feed ── */}
            {(transcript.length > 0 || isConnected) && (
                <div
                    className="mx-3 rounded-xl overflow-hidden"
                    style={{
                        backgroundColor: "rgba(255,255,255,0.03)",
                        border: "1px solid rgba(255,255,255,0.06)",
                    }}
                >
                    <div
                        className="px-3 py-1.5 flex items-center gap-1.5"
                        style={{ borderBottom: "1px solid rgba(255,255,255,0.05)" }}
                    >
                        <span className="text-[9px] font-semibold uppercase tracking-widest" style={{ color: "rgba(255,255,255,0.25)" }}>
                            Transcript
                        </span>
                    </div>
                    <div
                        className="flex flex-col gap-1.5 px-3 py-2 overflow-y-auto"
                        style={{ maxHeight: "110px", scrollbarWidth: "none" }}
                    >
                        {transcript.length === 0 ? (
                            <p className="text-[10px] text-center py-1" style={{ color: "rgba(255,255,255,0.18)" }}>
                                Transcript will appear here…
                            </p>
                        ) : (
                            transcript.map((entry) => (
                                <div
                                    key={entry.id}
                                    className={`flex gap-1.5 ${entry.role === "user" ? "justify-end" : "justify-start"}`}
                                >
                                    <div
                                        className="max-w-[85%] rounded-lg px-2.5 py-1 text-[10px] leading-relaxed"
                                        style={
                                            entry.role === "user"
                                                ? {
                                                    backgroundColor: "rgba(76,187,23,0.15)",
                                                    color: "rgba(255,255,255,0.75)",
                                                    borderRadius: "10px 10px 2px 10px",
                                                }
                                                : {
                                                    backgroundColor: "rgba(255,255,255,0.06)",
                                                    color: "rgba(255,255,255,0.55)",
                                                    borderRadius: "10px 10px 10px 2px",
                                                }
                                        }
                                    >
                                        {entry.text}
                                    </div>
                                </div>
                            ))
                        )}
                        <div ref={transcriptEndRef} />
                    </div>
                </div>
            )}

            {/* End call button */}
            <div className="flex justify-center px-3">
                <button
                    className="w-full flex items-center justify-center gap-2 px-4 py-2 rounded-xl text-sm font-medium transition-all hover:opacity-90"
                    style={{
                        backgroundColor: "rgba(255, 68, 68, 0.15)",
                        color: "#CD1C18",
                        border: "1px solid rgba(255, 68, 68, 0.3)",
                    }}
                    onClick={onDisconnect}
                >
                    <PhoneOff className="h-4 w-4" />
                    End Call
                </button>
            </div>

            <p className="text-center text-[9px] pb-2" style={{ color: "rgba(255,255,255,0.15)" }}>
                Powered by LiveKit
            </p>
        </div>
    );
}
