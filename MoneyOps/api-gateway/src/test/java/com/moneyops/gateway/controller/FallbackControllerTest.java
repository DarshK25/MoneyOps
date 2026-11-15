package com.moneyops.gateway.controller;

import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.http.HttpStatus;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;

import static org.assertj.core.api.Assertions.assertThat;

/**
 * Unit tests for FallbackController (circuit breaker fallback endpoint)
 */
class FallbackControllerTest {

    private FallbackController fallbackController;

    @BeforeEach
    void setUp() {
        fallbackController = new FallbackController();
    }

    private MockServerWebExchange exchangeWithCorrelation(String correlationId) {
        MockServerHttpRequest request = correlationId != null
            ? MockServerHttpRequest.get("/fallback/backend").header("X-Correlation-Id", correlationId).build()
            : MockServerHttpRequest.get("/fallback/backend").build();
        return MockServerWebExchange.from(request);
    }

    @Test
    void shouldReturn503WithStructuredBody() {
        MockServerWebExchange exchange = exchangeWithCorrelation("abc-123");

        var response = fallbackController.fallbackGet("backend", exchange);

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
        assertThat(response.getHeaders().getFirst("Retry-After")).isEqualTo("15");

        var body = response.getBody();
        assertThat(body.get("success")).isEqualTo(false);
        assertThat(body.get("code")).isEqualTo("CIRCUIT_OPEN");
        assertThat(body.get("service")).isEqualTo("backend");
        assertThat(body.get("retry_after_seconds")).isEqualTo("15");
        assertThat((String) body.get("message")).isNotBlank();
        assertThat((String) body.get("timestamp")).isNotBlank();
    }

    @Test
    void shouldEchoCorrelationIdFromRequest() {
        MockServerWebExchange exchange = exchangeWithCorrelation("corr-42");

        var response = fallbackController.fallbackGet("ai-gateway", exchange);

        assertThat(response.getHeaders().getFirst("X-Correlation-Id")).isEqualTo("corr-42");
        assertThat(response.getBody().get("correlation_id")).isEqualTo("corr-42");
    }

    @Test
    void shouldHandleMissingCorrelationId() {
        MockServerWebExchange exchange = exchangeWithCorrelation(null);

        var response = fallbackController.fallbackGet("voice-service", exchange);

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
        assertThat(response.getBody().get("service")).isEqualTo("voice-service");
        assertThat((String) response.getHeaders().getFirst("X-Correlation-Id")).isEmpty();
    }

    @Test
    void shouldReportWriteNotRetriedOnPost() {
        MockServerHttpRequest request = MockServerHttpRequest.post("/fallback/backend").build();
        MockServerWebExchange exchange = MockServerWebExchange.from(request);

        var response = fallbackController.fallbackPost("backend", exchange);

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
        String message = (String) response.getBody().get("message");
        assertThat(message).contains("not retried").contains("Write requests");
    }
}
