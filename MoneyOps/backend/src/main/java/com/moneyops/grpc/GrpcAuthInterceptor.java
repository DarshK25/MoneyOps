package com.moneyops.grpc;

import io.grpc.*;
import lombok.extern.slf4j.Slf4j;
import net.devh.boot.grpc.server.interceptor.GrpcGlobalServerInterceptor;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;

/**
 * gRPC Authentication Interceptor
 * 
 * Validates service-to-service authentication credentials before processing
 * any gRPC request. This interceptor runs BEFORE OrgContextServerInterceptor
 * to ensure that organization context is only established for authenticated callers.
 * 
 * Authentication mechanism:
 * - Validates INTERNAL_SERVICE_TOKEN in 'x-service-token' metadata
 * - Only authenticated internal services (e.g., ai-gateway) can call gRPC endpoints
 * - External callers without valid tokens are rejected with UNAUTHENTICATED status
 * 
 * Security:
 * - Protects against unauthorized cross-tenant data access via gRPC
 * - Prevents external callers from forging organization/user metadata
 * - Fail-closed: missing or invalid tokens are always rejected
 */
@Slf4j
@Component
@GrpcGlobalServerInterceptor
@Order(1)  // Run BEFORE OrgContextServerInterceptor (which is @Order(2))
public class GrpcAuthInterceptor implements ServerInterceptor {

    static final Metadata.Key<String> SERVICE_TOKEN_KEY =
            Metadata.Key.of("x-service-token", Metadata.ASCII_STRING_MARSHALLER);

    @Value("${INTERNAL_SERVICE_TOKEN:#{null}}")
    private String expectedServiceToken;

    @Override
    public <ReqT, RespT> ServerCall.Listener<ReqT> interceptCall(
            ServerCall<ReqT, RespT> call,
            Metadata headers,
            ServerCallHandler<ReqT, RespT> next) {

        // Extract service token from metadata
        String providedToken = headers.get(SERVICE_TOKEN_KEY);

        // Validate configuration
        if (expectedServiceToken == null || expectedServiceToken.isBlank()) {
            log.error("INTERNAL_SERVICE_TOKEN not configured - gRPC security disabled");
            call.close(
                    Status.INTERNAL
                            .withDescription("Service authentication not configured"),
                    new Metadata()
            );
            return new ServerCall.Listener<>() {};
        }

        // Reject requests with missing service token
        if (!StringUtils.hasText(providedToken)) {
            log.warn("gRPC call rejected: missing service token, method={}", 
                    call.getMethodDescriptor().getFullMethodName());
            call.close(
                    Status.UNAUTHENTICATED
                            .withDescription("Missing service authentication token"),
                    new Metadata()
            );
            return new ServerCall.Listener<>() {};
        }

        // Validate service token
        if (!providedToken.equals(expectedServiceToken)) {
            log.warn("gRPC call rejected: invalid service token, method={}", 
                    call.getMethodDescriptor().getFullMethodName());
            call.close(
                    Status.UNAUTHENTICATED
                            .withDescription("Invalid service authentication token"),
                    new Metadata()
            );
            return new ServerCall.Listener<>() {};
        }

        // Token is valid - log and proceed to next interceptor
        log.debug("gRPC call authenticated, method={}", 
                call.getMethodDescriptor().getFullMethodName());

        // Proceed to OrgContextServerInterceptor which will populate OrgContext
        return next.startCall(call, headers);
    }
}
