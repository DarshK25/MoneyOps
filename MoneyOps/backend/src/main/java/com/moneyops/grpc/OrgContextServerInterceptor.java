package com.moneyops.grpc;

import com.moneyops.shared.utils.OrgContext;
import io.grpc.Metadata;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import io.grpc.ServerInterceptor;
import net.devh.boot.grpc.server.interceptor.GrpcGlobalServerInterceptor;
import org.springframework.stereotype.Component;

/**
 * Populates {@link OrgContext} from gRPC request metadata so that every gRPC
 * call has the same tenant/user attribution the HTTP filters provide.
 *
 * Metadata keys (lowercase, matching the HTTP header names):
 *   x-org-id  — organization id
 *   x-user-id — acting user id
 *
 * Without this, anything downstream that reads OrgContext (audit logging,
 * created-by attribution) sees null during gRPC calls.
 *
 * ThreadLocal note: interceptCall() may run on a different thread than the
 * listener callbacks that invoke the service handler, so the ids are
 * re-applied inside each callback and cleared right after — the values are
 * only guaranteed visible while a service method is executing.
 */
@Component
@GrpcGlobalServerInterceptor
public class OrgContextServerInterceptor implements ServerInterceptor {

    static final Metadata.Key<String> ORG_ID_KEY =
            Metadata.Key.of("x-org-id", Metadata.ASCII_STRING_MARSHALLER);
    static final Metadata.Key<String> USER_ID_KEY =
            Metadata.Key.of("x-user-id", Metadata.ASCII_STRING_MARSHALLER);

    @Override
    public <ReqT, RespT> ServerCall.Listener<ReqT> interceptCall(
            ServerCall<ReqT, RespT> call, Metadata headers,
            ServerCallHandler<ReqT, RespT> next) {

        final String orgId = blankToNull(headers.get(ORG_ID_KEY));
        final String userId = blankToNull(headers.get(USER_ID_KEY));

        ServerCall.Listener<ReqT> delegate = next.startCall(call, headers);
        return new ServerCall.Listener<>() {
            @Override
            public void onMessage(ReqT message) {
                apply(orgId, userId);
                try {
                    delegate.onMessage(message);
                } finally {
                    OrgContext.clear();
                }
            }

            @Override
            public void onHalfClose() {
                apply(orgId, userId);
                try {
                    delegate.onHalfClose();
                } finally {
                    OrgContext.clear();
                }
            }

            @Override
            public void onCancel() {
                OrgContext.clear();
                delegate.onCancel();
            }

            @Override
            public void onComplete() {
                OrgContext.clear();
                delegate.onComplete();
            }

            @Override
            public void onReady() {
                delegate.onReady();
            }
        };
    }

    private static void apply(String orgId, String userId) {
        // Reset first so a stale ThreadLocal from a previous call on this
        // thread can never leak into a request that carries no metadata.
        OrgContext.clear();
        if (orgId != null) {
            OrgContext.setOrgId(orgId);
        }
        if (userId != null) {
            OrgContext.setUserId(userId);
        }
    }

    private static String blankToNull(String value) {
        return (value == null || value.isBlank()) ? null : value;
    }
}
