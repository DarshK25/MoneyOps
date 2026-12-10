/**
 * Keep-Alive Service
 * Prevents Render free-tier services from spinning down after 15 minutes of inactivity
 * by pinging health endpoints every 10 minutes.
 */

const IS_LOCALHOST =
    typeof window !== "undefined" &&
    (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");

const SERVICES = IS_LOCALHOST
    ? [
        { name: 'ai-gateway', url: '/api/v1/health/live', mode: 'cors' },
        { name: 'backend', url: '/api/auth/login', mode: 'no-cors', method: 'HEAD' },
      ]
    : [
        { name: 'ai-gateway', url: '/api/v1/health/live', mode: 'cors' },
        { name: 'api-gateway', url: '/health/api-gateway', mode: 'cors' },
        { name: 'backend', url: '/health/backend', mode: 'cors' },
        { name: 'voice-service', url: '/voice-health/live', mode: 'cors' },
      ];

const PING_INTERVAL_MS = 8 * 60 * 1000; // 8 minutes (safely under Render 15m idle sleep)
const STORAGE_KEY = 'moneyops:last-keepalive-ping';
const MIN_PING_INTERVAL_MS = 7 * 60 * 1000; // Don't ping more than once every 7 minutes

class KeepAliveService {
    constructor() {
        this.intervalId = null;
        this.isRunning = false;
    }

    /**
     * Check if services need to be pinged based on last ping timestamp
     */
    shouldPing() {
        try {
            const lastPing = localStorage.getItem(STORAGE_KEY);
            if (!lastPing) return true;
            
            const elapsed = Date.now() - parseInt(lastPing, 10);
            return elapsed > MIN_PING_INTERVAL_MS;
        } catch (error) {
            console.warn('[KeepAlive] Error checking last ping:', error);
            return true;
        }
    }

    /**
     * Update last ping timestamp
     */
    updateLastPing() {
        try {
            localStorage.setItem(STORAGE_KEY, Date.now().toString());
        } catch (error) {
            console.warn('[KeepAlive] Error updating last ping:', error);
        }
    }

    /**
     * Ping a single service health endpoint
     */
    async pingService(service) {
        const controller = new AbortController();
        const timeout = setTimeout(() => controller.abort(), 45000);

        try {
            const response = await fetch(service.url, {
                method: service.method || 'GET',
                signal: controller.signal,
                cache: 'no-store',
                mode: service.mode || 'cors',
            });
            clearTimeout(timeout);
            
            if (response.ok || response.type === 'opaque') {
                console.debug(`[KeepAlive] ✓ ${service.name} is awake`);
                return true;
            } else {
                console.warn(`[KeepAlive] ⚠ ${service.name} returned ${response.status}`);
                return false;
            }
        } catch (error) {
            clearTimeout(timeout);
            console.warn(`[KeepAlive] ✗ ${service.name} ping failed:`, error.message);
            return false;
        }
    }

    /**
     * Ping all services
     */
    async pingAll() {
        if (!this.shouldPing()) {
            console.debug('[KeepAlive] Skipping ping (too soon since last ping)');
            return;
        }

        console.log('[KeepAlive] Pinging all services...');
        const results = await Promise.allSettled(
            SERVICES.map(service => this.pingService(service))
        );

        const awakeCount = results.filter(r => r.status === 'fulfilled' && r.value).length;
        console.log(`[KeepAlive] ${awakeCount}/${SERVICES.length} services responded`);

        this.updateLastPing();
    }

    /**
     * Check if any service is cold (health check fails)
     * Returns array of cold service names
     */
    async checkColdServices() {
        console.log('[KeepAlive] Checking for cold services...');
        const results = await Promise.allSettled(
            SERVICES.map(async service => {
                const isAwake = await this.pingService(service);
                return { name: service.name, isAwake };
            })
        );

        const coldServices = results
            .filter(r => r.status === 'fulfilled' && !r.value.isAwake)
            .map(r => r.value.name);

        return coldServices;
    }

    warmupCore() {
        const core = SERVICES.filter((s) => s.name === 'backend' || s.name === 'api-gateway' || s.name === 'ai-gateway');
        Promise.allSettled(core.map((service) => this.pingService(service))).catch(() => {});
    }

    /**
     * Start the keep-alive service
     */
    start() {
        if (this.isRunning) {
            console.warn('[KeepAlive] Service is already running');
            return;
        }

        console.log('[KeepAlive] Starting keep-alive service');
        this.isRunning = true;

        // Ping immediately on start
        this.pingAll();

        // Set up interval to ping every 10 minutes
        this.intervalId = setInterval(() => {
            this.pingAll();
        }, PING_INTERVAL_MS);

        // Listen for visibility changes to ping when user returns
        document.addEventListener('visibilitychange', this.handleVisibilityChange);
    }

    /**
     * Stop the keep-alive service
     */
    stop() {
        if (!this.isRunning) {
            return;
        }

        console.log('[KeepAlive] Stopping keep-alive service');
        this.isRunning = false;

        if (this.intervalId) {
            clearInterval(this.intervalId);
            this.intervalId = null;
        }

        document.removeEventListener('visibilitychange', this.handleVisibilityChange);
    }

    /**
     * Handle visibility changes (when user switches tabs)
     */
    handleVisibilityChange = () => {
        if (document.visibilityState === 'visible' && this.shouldPing()) {
            console.log('[KeepAlive] Tab became visible, pinging services...');
            this.pingAll();
        }
    }

    /**
     * Get service status
     */
    getStatus() {
        return {
            isRunning: this.isRunning,
            lastPing: localStorage.getItem(STORAGE_KEY),
            services: SERVICES.map(s => s.name),
        };
    }
}

// Create singleton instance
const keepAliveService = new KeepAliveService();

export default keepAliveService;
