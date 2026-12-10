import { useEffect, useState } from "react";
import { useAuth } from "@/contexts/AuthContext";
import { useLocation, useNavigate } from "react-router-dom";
import keepAliveService from "@/services/keepAliveService";

export default function SignUpPage() {
    const { signUp, demoSignIn } = useAuth();
    const navigate = useNavigate();
    const location = useLocation();
    const redirectUrl = location.state?.from?.pathname || "/dashboard";
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [name, setName] = useState("");
    const [error, setError] = useState("");
    const [loading, setLoading] = useState(false);
    const [demoLoading, setDemoLoading] = useState(false);

    useEffect(() => {
        keepAliveService.warmupCore();
    }, []);

    const handleSubmit = async (e) => {
        e.preventDefault();
        setError("");
        setLoading(true);
        const result = await signUp(email, password, name);
        setLoading(false);
        if (result.success) {
            navigate(redirectUrl, { replace: true });
        } else {
            setError(result.error || "We couldn't create your account. Please try again.");
        }
    };

    const handleDemoLogin = async () => {
        setError("");
        setDemoLoading(true);
        const result = await demoSignIn();
        setDemoLoading(false);
        if (result.success) {
            navigate("/dashboard", { replace: true });
        } else {
            setError(result.error || "Could not launch the demo workspace. Please try again.");
        }
    };

    return (
        <div className="min-h-screen flex items-center justify-center bg-gray-50 p-4">
            <div className="max-w-md w-full space-y-6 p-8 bg-white rounded-lg shadow">
                <h2 className="text-3xl font-bold text-center text-gray-900">Create Account</h2>
                {error && <div className="bg-red-50 text-red-600 p-3 rounded text-sm">{error}</div>}
                <form onSubmit={handleSubmit} className="space-y-5">
                    <div>
                        <label className="block text-sm font-medium text-gray-700">Full Name</label>
                        <input
                            type="text"
                            value={name}
                            onChange={(e) => setName(e.target.value)}
                            required
                            className="mt-1 block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm bg-white text-gray-900 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500"
                        />
                    </div>
                    <div>
                        <label className="block text-sm font-medium text-gray-700">Email</label>
                        <input
                            type="email"
                            value={email}
                            onChange={(e) => setEmail(e.target.value)}
                            required
                            className="mt-1 block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm bg-white text-gray-900 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500"
                        />
                    </div>
                    <div>
                        <label className="block text-sm font-medium text-gray-700">Password</label>
                        <input
                            type="password"
                            value={password}
                            onChange={(e) => setPassword(e.target.value)}
                            required
                            className="mt-1 block w-full px-3 py-2 border border-gray-300 rounded-md shadow-sm bg-white text-gray-900 focus:outline-none focus:ring-indigo-500 focus:border-indigo-500"
                        />
                    </div>
                    <button
                        type="submit"
                        disabled={loading}
                        className="w-full flex justify-center py-2 px-4 border border-transparent rounded-md shadow-sm text-white bg-indigo-600 hover:bg-indigo-700 focus:outline-none focus:ring-2 focus:ring-offset-2 focus:ring-indigo-500 disabled:opacity-50"
                    >
                        {loading ? "Creating account..." : "Sign Up"}
                    </button>
                </form>

                {/* Demo Workspace Credentials */}
                <div className="border border-emerald-200 bg-emerald-50/70 rounded-lg p-4 space-y-2.5">
                    <div className="flex items-center justify-between">
                        <span className="text-xs font-semibold uppercase tracking-wide text-emerald-800">
                            Test / Demo Account
                        </span>
                        <span className="text-[11px] font-medium text-emerald-700">
                            VoltNest Energy Pvt. Ltd.
                        </span>
                    </div>
                    <div className="text-xs text-gray-700 space-y-1 bg-white rounded border border-emerald-100 p-2.5">
                        <p><span className="font-medium">Email:</span> <code className="select-all font-mono">demo@moneyops.in</code></p>
                        <p><span className="font-medium">Password:</span> <code className="select-all font-mono">MoneyOps@2026</code></p>
                    </div>
                    <p className="text-[11px] text-amber-800 bg-amber-50 border border-amber-200 rounded px-2.5 py-1.5">
                        <strong>Note:</strong> Your actions in this shared test workspace are being recorded.
                    </p>
                    <button
                        type="button"
                        onClick={handleDemoLogin}
                        disabled={demoLoading}
                        className="w-full py-2 px-3 rounded-md text-sm font-medium text-white bg-emerald-600 hover:bg-emerald-700 disabled:opacity-50 transition-colors"
                    >
                        {demoLoading ? "Entering Demo Workspace..." : "Enter Demo Workspace"}
                    </button>
                </div>

                <div className="text-center text-sm text-gray-600">
                    Already have an account?{" "}
                    <button
                        type="button"
                        onClick={() => navigate("/auth/sign-in", { state: { from: { pathname: redirectUrl } } })}
                        className="text-indigo-600 hover:underline font-medium"
                    >
                        Sign in
                    </button>
                </div>
            </div>
        </div>
    );
}
