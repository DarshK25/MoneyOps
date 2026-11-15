package com.moneyops.gateway.controller;

import lombok.extern.slf4j.Slf4j;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ServerWebExchange;

import java.time.Instant;
import java.util.Map;

/**
 * FallbackController - Circuit breaker fallback endpoint.
 *
 * When a downstream service (backend / AI gateway / voice service) fails or
 * its circuit is OPEN, the gateway's CircuitBreaker filter forwards here
 * (fallbackUri: forward:/fallback/{service}) instead of letting the raw
 * connect error / timeout reach the client.
 *
 * The response is a structured 503 with Retry-After so clients (frontend and
 * agents) can back off and retry instead of mistaking the failure for a bug.
 */
@Slf4j
@RestController
@RequestMapping("/fallback")
public class FallbackController {

    private static final String RETRY_AFTER_SECONDS = "15";

    private String correlate(ServerWebExchange exchange) {
        return exchange.getRequest().getHeaders().getFirst("X-Correlation-Id");
    }

    @GetMapping("/{service}")
    public ResponseEntity<Map<String, Object>> fallbackGet(@PathVariable String service,
                                                           ServerWebExchange exchange) {
        return respond(service, exchange, "Request not served. Circuit breaker protected you from a degraded service.");
    }

    @PostMapping("/{service}")
    public ResponseEntity<Map<String, Object>> fallbackPost(@PathVariable String service,
                                                            ServerWebExchange exchange) {
        return respond(service, exchange, "Write requests are not retried during circuit breaks. Please try again shortly.");
    }

    private ResponseEntity<Map<String, Object>> respond(String service,
                                                        ServerWebExchange exchange,
                                                        String message) {
        String correlationId = correlate(exchange);
        log.warn("circuit_breaker_fallback route_id={} correlation_id={}", service, correlationId);

        var body = new java.util.LinkedHashMap<String, Object>();
        body.put("success", false);
        body.put("code", "CIRCUIT_OPEN");
        body.put("service", service);
        body.put("message", message);
        body.put("retry_after_seconds", RETRY_AFTER_SECONDS);
        body.put("correlation_id", correlationId);
        body.put("timestamp", Instant.now().toString());

        return ResponseEntity.status(HttpStatus.SERVICE_UNAVAILABLE)
            .contentType(MediaType.APPLICATION_JSON)
            .header("Retry-After", RETRY_AFTER_SECONDS)
            .header("X-Correlation-Id", correlationId == null ? "" : correlationId)
            .body(body);
    }
}
