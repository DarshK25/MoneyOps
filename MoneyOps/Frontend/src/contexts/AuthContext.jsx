import { createContext, useContext, useEffect, useState } from "react";
import { api, prefetchWorkspaceData } from "@/lib/api";
import { authClient } from "@/lib/auth";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [isLoaded, setIsLoaded] = useState(false);
  const [isSignedIn, setIsSignedIn] = useState(false);

  useEffect(() => {
    // Load user from localStorage on mount
    const storedUser = authClient.getUser();
    const storedToken = authClient.getToken();
    if (storedUser && storedToken) {
      setUser(storedUser);
      setIsSignedIn(true);
      if (storedUser.orgId && storedUser.id) {
        prefetchWorkspaceData(storedUser.orgId, storedUser.id);
      }
    } else {
      // Clean up stale data if either is missing
      authClient.clearAuth();
    }
    setIsLoaded(true);
  }, []);

  const signIn = async (email, password) => {
    try {
      const { data: body } = await api.post('/api/auth/login', { email, password });
      const payload = body.data || body;
      const userData = {
        id: payload.userId || payload.id,
        email: payload.email,
        fullName: payload.name || payload.fullName,
        firstName: payload.firstName || payload.name?.split(' ')[0],
        orgId: payload.orgId || null,
        primaryEmailAddress: { emailAddress: payload.email }
      };

      authClient.setAuth(userData, payload.token);
      setUser(userData);
      setIsSignedIn(true);
      return { success: true };
    } catch (error) {
      console.error('Sign in error:', error);
      return { success: false, error: error.message };
    }
  };

  const signUp = async (email, password, name) => {
    try {
      await api.post('/api/auth/register', { email, password, name });
      return await signIn(email, password);
    } catch (error) {
      console.error('Sign up error:', error);
      return { success: false, error: error.message || error };
    }
  };

  const signOut = () => {
    authClient.clearAuth();
    localStorage.removeItem('moneyops_demo_session');
    setUser(null);
    setIsSignedIn(false);
  };

  const demoSignIn = async () => {
    const maxAttempts = 4;
    for (let attempt = 1; attempt <= maxAttempts; attempt += 1) {
      try {
        const { data: body } = await api.post('/api/auth/demo-login', undefined, { timeoutMs: 45000 });
        const payload = body?.data || body;
        if (!payload?.token || !payload?.userId) {
          return { success: false, error: 'Demo session could not be initialized.' };
        }
        localStorage.setItem('moneyops_demo_session', 'true');
        return applySession(payload);
      } catch (error) {
        const status = error?.response?.status;
        const isTransient = !status || status >= 502 || error?.name === 'AbortError';
        if (isTransient && attempt < maxAttempts) {
          await new Promise((r) => setTimeout(r, 3000));
          continue;
        }
        console.error('Demo sign in error:', error);
        return { success: false, error: error.message || 'Failed to launch demo workspace' };
      }
    }
    return { success: false, error: 'Server is still waking up. Please try again in a moment.' };
  };

  const refreshUser = async () => {
    try {
      // Ask the backend for a token rebuilt from the current DB user record.
      // Onboarding adds an org after signup, and the original JWT has no
      // orgId claim, so reusing the old token breaks services that only read
      // the JWT (the AI gateway rejects the org header and the client logs out).
      const { data: body } = await api.post('/api/auth/refresh');
      const payload = body?.data || body;
      if (!payload?.token || !payload?.userId) {
        return { success: false, error: 'The server did not return a refreshed session.' };
      }
      const formattedUser = {
        id: payload.userId,
        email: payload.email,
        fullName: payload.name || payload.fullName,
        firstName: payload.firstName || payload.name?.split(' ')[0],
        orgId: payload.orgId || null,
        primaryEmailAddress: { emailAddress: payload.email }
      };
      authClient.setAuth(formattedUser, payload.token);
      setUser(formattedUser);
      return { success: true, user: formattedUser };
    } catch (error) {
      console.error('Refresh user error:', error);
      return { success: false, error: error.message };
    }
  };

  const getToken = async () => {
    return authClient.getToken();
  };

  const applySession = (session) => {
    if (!session?.token || !session?.userId) {
      return { success: false, error: "The server returned an incomplete session." };
    }
    const formattedUser = {
      id: session.userId,
      email: session.email,
      fullName: session.name || session.fullName,
      firstName: session.firstName || session.name?.split(' ')[0],
      orgId: session.orgId || null,
      primaryEmailAddress: { emailAddress: session.email }
    };
    authClient.setAuth(formattedUser, session.token);
    setUser(formattedUser);
    setIsSignedIn(true);
    if (formattedUser.orgId && formattedUser.id) {
      prefetchWorkspaceData(formattedUser.orgId, formattedUser.id);
    }
    return { success: true, user: formattedUser };
  };

  const setToken = async (token) => {
    try {
      localStorage.setItem('moneyops_auth_token', token);
      const { data: body } = await api.get('/api/users/me');
      const payload = body.data || body;
      const formattedUser = {
        id: payload.id,
        email: payload.email,
        fullName: payload.name || payload.fullName,
        firstName: payload.firstName || payload.name?.split(' ')[0],
        orgId: payload.orgId || null,
        primaryEmailAddress: { emailAddress: payload.email }
      };

      authClient.setAuth(formattedUser, token);
      setUser(formattedUser);
      setIsSignedIn(true);
      return { success: true };
    } catch (error) {
      localStorage.removeItem('moneyops_auth_token');
      console.error('Set token error:', error);
      return { success: false, error: error.message };
    }
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isLoaded,
        isSignedIn,
        signIn,
        signUp,
        demoSignIn,
        signOut,
        refreshUser,
        getToken,
        setToken,
        applySession
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// Custom auth hook for current user
export function useUser() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useUser must be used within AuthProvider');
  }
  return {
    user: context.user,
    isLoaded: context.isLoaded,
    isSignedIn: context.isSignedIn,
    refreshUser: context.refreshUser,
    applySession: context.applySession,
    getToken: context.getToken,
    setToken: context.setToken
  };
}

// Custom auth hook for auth state
export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within AuthProvider');
  }
  return {
    userId: context.user?.id,
    isLoaded: context.isLoaded,
    isSignedIn: context.isSignedIn,
    signIn: context.signIn,
    signUp: context.signUp,
    demoSignIn: context.demoSignIn,
    signOut: context.signOut,
    getToken: context.getToken,
    setToken: context.setToken,
    orgId: context.user?.orgId || null
  };
}
