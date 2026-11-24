package com.moneyops.config;

import io.opentelemetry.api.OpenTelemetry;
import io.opentelemetry.instrumentation.grpc.v1_6.GrpcTelemetry;
import net.devh.boot.grpc.server.interceptor.GrpcGlobalServerInterceptor;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

/**
 * gRPC Server Tracing Configuration
 * Instruments all gRPC server methods with OpenTelemetry spans
 */
@Configuration
public class GrpcTracingConfiguration {

    @Bean
    @GrpcGlobalServerInterceptor
    public io.grpc.ServerInterceptor grpcServerTracingInterceptor(OpenTelemetry openTelemetry) {
        return GrpcTelemetry.create(openTelemetry).newServerInterceptor();
    }
}
