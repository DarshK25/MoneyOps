import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { AuthProvider } from "@/contexts/AuthContext";
import "./index.css";
import App from "./App.jsx";
import { ThemeProvider } from "@/components/theme-provider";
import { OnboardingProvider } from "@/hooks/useOnboardingStatus";
import { SettingsProvider } from "@/hooks/useSettings";

// Force dark theme always across the whole app
document.documentElement.classList.add("dark");

createRoot(document.getElementById("root")).render(
    <StrictMode>
        <AuthProvider>
            <ThemeProvider attribute="class" defaultTheme="dark" enableSystem={false}>
                <BrowserRouter
                    future={{
                        v7_startTransition: true,
                        v7_relativeSplatPath: true,
                    }}
                >
                    <OnboardingProvider>
                        <SettingsProvider>
                            <App />
                        </SettingsProvider>
                    </OnboardingProvider>
                </BrowserRouter>
            </ThemeProvider>
        </AuthProvider>
    </StrictMode>
);
