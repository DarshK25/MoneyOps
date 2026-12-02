package com.moneyops.security;

import io.micrometer.tracing.Tracer;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.MDC;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.core.annotation.Order;
import org.springframework.lang.NonNull;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;

/**
 * Filter to inject trace ID into MDC for structured logging
 */
@Component
@Order(1) // Execute early in filter chain
public class TracingFilter extends OncePerRequestFilter {

    private final Tracer tracer;

    public TracingFilter(ObjectProvider<Tracer> tracerProvider) {
        this.tracer = tracerProvider.getIfAvailable();
    }

    @Override
    protected void doFilterInternal(
            @NonNull HttpServletRequest request,
            @NonNull HttpServletResponse response,
            @NonNull FilterChain filterChain
    ) throws ServletException, IOException {
        try {
            // Extract trace ID from current span (tracer is null in slice tests)
            var currentSpan = tracer != null ? tracer.currentSpan() : null;
            if (currentSpan != null && currentSpan.context() != null) {
                String traceId = currentSpan.context().traceId();
                String spanId = currentSpan.context().spanId();
                
                // Inject into MDC for logging
                MDC.put("trace_id", traceId);
                MDC.put("span_id", spanId);
                
                // Also add to response headers for debugging
                response.setHeader("X-Trace-Id", traceId);
            }

            filterChain.doFilter(request, response);
        } finally {
            // Clean up MDC
            MDC.remove("trace_id");
            MDC.remove("span_id");
        }
    }
}
