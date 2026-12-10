import { authClient } from "@/lib/auth";

const API_BASE = import.meta.env.VITE_API_URL || "";

// Two-tier Stale-While-Revalidate cache (RAM L1 + sessionStorage L2) scoped per tenant/user
const cache = new Map();
const SESSION_CACHE_PREFIX = "mo_swr_v1:";
const FRESH_TTL = 45000; // 45s fresh window
const STALE_TTL = 300000; // 5m SWR window for near-instant tab switching

// Request deduplication - prevent identical simultaneous requests
const pendingRequests = new Map();

function getScopePrefix() {
  const u = authClient.getUser();
  if (!u?.id) return "anon";
  return `${u.orgId || "no-org"}:${u.id}`;
}

function getCacheKey(endpoint, options = {}) {
  return `${getScopePrefix()}:${options.method || "GET"}:${endpoint}`;
}

function readCachedEntry(cacheKey) {
  let entry = cache.get(cacheKey);
  if (!entry && typeof window !== "undefined") {
    try {
      const raw = window.sessionStorage.getItem(`${SESSION_CACHE_PREFIX}${cacheKey}`);
      if (raw) {
        entry = JSON.parse(raw);
        cache.set(cacheKey, entry);
      }
    } catch {
      // ignore storage errors
    }
  }
  if (!entry) return null;
  const age = Date.now() - entry.timestamp;
  if (age > STALE_TTL) {
    cache.delete(cacheKey);
    return null;
  }
  return { ...entry, isFresh: age <= FRESH_TTL };
}

function writeCachedEntry(cacheKey, result) {
  if (!result || result.data instanceof Blob) return;
  const entry = { data: result, timestamp: Date.now() };
  cache.set(cacheKey, entry);
  if (typeof window !== "undefined") {
    try {
      const serialized = JSON.stringify(entry);
      if (serialized.length < 180000) {
        window.sessionStorage.setItem(`${SESSION_CACHE_PREFIX}${cacheKey}`, serialized);
      }
    } catch {
      // ignore quota limits
    }
  }
}

class ApiClient {
  async request(endpoint, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const cacheKey = getCacheKey(endpoint, { ...options, method });
    const bypassCache = Boolean(options.skipCache || options.forceRefresh);

    // For GET requests (excluding auth endpoints), check SWR cache first
    if (method === "GET" && !bypassCache && !endpoint.includes("/auth/")) {
      const cached = readCachedEntry(cacheKey);
      if (cached) {
        if (!cached.isFresh && !pendingRequests.has(cacheKey)) {
          // Silently revalidate stale cache in background
          this._executeAndCache(endpoint, options, cacheKey, method).catch(() => {});
        }
        return cached.data;
      }
    }

    // Deduplicate identical pending GET requests
    if (method === "GET" && pendingRequests.has(cacheKey)) {
      return pendingRequests.get(cacheKey);
    }

    const requestPromise = this._executeAndCache(endpoint, options, cacheKey, method);

    if (method === "GET") {
      pendingRequests.set(cacheKey, requestPromise);
    }

    try {
      return await requestPromise;
    } finally {
      pendingRequests.delete(cacheKey);
    }
  }

  async _executeAndCache(endpoint, options, cacheKey, method) {
    const token = authClient.getToken();
    const headers = {
      ...options.headers,
    };

    if (token) {
      headers["Authorization"] = `Bearer ${token}`;
    }

    let body = options.body;
    if (body && !(body instanceof FormData) && typeof body !== "string") {
      headers["Content-Type"] = headers["Content-Type"] || "application/json";
      body = JSON.stringify(body);
    }

    const userData = authClient.getUser();
    if (userData) {
      if (!headers["X-Org-Id"] && !headers["x-org-id"] && userData.orgId) {
        headers["X-Org-Id"] = userData.orgId;
      }
      if (!headers["X-User-Id"] && !headers["x-user-id"] && userData.id) {
        headers["X-User-Id"] = userData.id;
      }
    }

    const result = await this._fetch(`${API_BASE}${endpoint}`, {
      ...options,
      body,
      headers,
    });

    if (method === "GET" && result?.data && !endpoint.includes("/auth/")) {
      writeCachedEntry(cacheKey, result);
    }

    return result;
  }

  async _fetch(url, options) {
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const timeoutMs = options.timeoutMs || (url.includes("/agent/") || url.includes("/market/") ? 45000 : 25000);
    const timer = controller ? setTimeout(() => controller.abort(), timeoutMs) : null;

    try {
      const response = await fetch(url, {
        ...options,
        signal: options.signal || controller?.signal,
      });

      const contentType = response.headers.get("content-type") || "";
      let data;
      if (contentType.includes("application/json")) {
        data = await response.json();
      } else {
        data = await response.blob();
      }

      if (response.status === 401 && !url.includes("/auth/")) {
        const message = data?.message || data?.error || "Unauthorized";
        const isWorkspaceContextError = /organization|org[-_ ]?id|workspace/i.test(message);
        if (!isWorkspaceContextError) {
          authClient.clearAuth();
          if (typeof window !== "undefined") {
            window.location.href = "/auth/sign-in";
          }
        }
        throw new Error(message);
      }

      if (!response.ok) {
        const message = data.message || data.error || `Request failed: ${response.status}`;
        throw Object.assign(new Error(message), { response: { status: response.status, data } });
      }

      return { data, status: response.status };
    } finally {
      if (timer) clearTimeout(timer);
    }
  }

  invalidateCache(endpoint) {
    const targets = [endpoint, "/api/finance-intelligence", "/api/invoices/summary", "/api/cashflow", "/api/compliance/status"];
    for (const key of Array.from(cache.keys())) {
      if (targets.some((t) => key.includes(t))) {
        cache.delete(key);
      }
    }
    if (typeof window !== "undefined") {
      try {
        for (let i = window.sessionStorage.length - 1; i >= 0; i -= 1) {
          const storageKey = window.sessionStorage.key(i);
          if (storageKey && storageKey.startsWith(SESSION_CACHE_PREFIX)) {
            if (targets.some((t) => storageKey.includes(t))) {
              window.sessionStorage.removeItem(storageKey);
            }
          }
        }
      } catch {
        // ignore storage errors
      }
    }
  }

  clearCache() {
    cache.clear();
    if (typeof window !== "undefined") {
      try {
        for (let i = window.sessionStorage.length - 1; i >= 0; i -= 1) {
          const storageKey = window.sessionStorage.key(i);
          if (storageKey && storageKey.startsWith(SESSION_CACHE_PREFIX)) {
            window.sessionStorage.removeItem(storageKey);
          }
        }
      } catch {
        // ignore storage errors
      }
    }
  }

  get(endpoint, paramsOrConfig, config) {
    let query = "";
    let requestConfig = { ...config };
    if (paramsOrConfig && typeof paramsOrConfig === "object") {
      const isConfig = "headers" in paramsOrConfig || "responseType" in paramsOrConfig || "skipCache" in paramsOrConfig;
      if (isConfig) {
        requestConfig = { ...paramsOrConfig, ...config };
      } else {
        query = "?" + new URLSearchParams(paramsOrConfig).toString();
      }
    }
    return this.request(`${endpoint}${query}`, { method: "GET", ...requestConfig });
  }

  post(endpoint, body, config) {
    const result = this.request(endpoint, { method: "POST", body, ...config });
    if (endpoint.startsWith("/api/") && !endpoint.includes("/agent/chat")) {
      const baseEndpoint = endpoint.split("?")[0];
      this.invalidateCache(baseEndpoint);
    }
    return result;
  }

  put(endpoint, body, config) {
    const result = this.request(endpoint, { method: "PUT", body, ...config });
    if (endpoint.startsWith("/api/")) {
      const baseEndpoint = endpoint.split("?")[0];
      this.invalidateCache(baseEndpoint);
    }
    return result;
  }

  patch(endpoint, body, config) {
    const result = this.request(endpoint, { method: "PATCH", body, ...config });
    if (endpoint.startsWith("/api/")) {
      const baseEndpoint = endpoint.split("?")[0];
      this.invalidateCache(baseEndpoint);
    }
    return result;
  }

  delete(endpoint, config) {
    const result = this.request(endpoint, { method: "DELETE", ...config });
    if (endpoint.startsWith("/api/")) {
      const baseEndpoint = endpoint.split("?")[0];
      this.invalidateCache(baseEndpoint);
    }
    return result;
  }
}

export const api = new ApiClient();

/**
 * Warm workspace caches immediately after sign-in/hydration so switching across
 * Finance, AI Agent, Compliance, Market, and Workspace routes renders without blocking spinners.
 */
export function prefetchWorkspaceData(orgId, userId) {
  if (!orgId || !userId || typeof window === "undefined") return;
  const requests = [
    api.get("/api/org/my"),
    api.get(`/api/org/${orgId}`),
    api.get("/api/finance-intelligence/metrics", { businessId: 1 }),
    api.get("/api/finance-intelligence/budget", { businessId: 1 }),
    api.get("/api/invoices", { page: "0", size: "20" }),
    api.get("/api/invoices/summary"),
    api.get("/api/clients"),
    api.get("/api/transactions"),
    api.get("/api/compliance/status", { businessId: 1, userId }),
    api.get("/api/users", { orgId }),
    api.get("/api/v1/market/intelligence", { org_uuid: orgId, business_id: 1, user_id: userId }),
  ];
  Promise.allSettled(requests).catch(() => {});
}
