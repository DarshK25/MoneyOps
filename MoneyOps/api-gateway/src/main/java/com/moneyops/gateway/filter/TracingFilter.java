package com.moneyops.gateway.filter;

import io.micrometer.tracing.Tracer;
import org.slf4j.MDC;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

/**
 * Global filter to inject trace ID into MDC for structured logging in API Gateway
 */
@Component
public class TracingFilter implements GlobalFilter, Ordered {

    private final Tracer tracer;

    public TracingFilter(Tracer tracer) {
        this.tracer = tracer;
    }

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
        return chain.filter(exchange)
                .contextWrite(context -> {
                    // Extract trace ID from current span
                    var currentSpan = tracer.currentSpan();
                    if (currentSpan != null && currentSpan.context() != null) {
                        String traceId = currentSpan.context().traceId();
                        String spanId = currentSpan.context().spanId();
                        
                        // Inject into MDC for logging
                        MDC.put("trace_id", traceId);
                        MDC.put("span_id", spanId);
                        
                        // Also add to response headers for debugging
                        exchange.getResponse().getHeaders().add("X-Trace-Id", traceId);
                    }
                    return context;
                })
                .doFinally(signalType -> {
                    // Clean up MDC
                    MDC.remove("trace_id");
                    MDC.remove("span_id");
                });
    }

    @Override
    public int getOrder() {
        return Ordered.HIGHEST_PRECEDENCE;
    }
}
