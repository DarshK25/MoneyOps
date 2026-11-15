package com.moneyops.grpc;

import com.moneyops.shared.utils.OrgContext;
import io.grpc.Metadata;
import io.grpc.ServerCall;
import io.grpc.ServerCallHandler;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class OrgContextServerInterceptorTest {

    private OrgContextServerInterceptor interceptor;

    @BeforeEach
    void setUp() {
        interceptor = new OrgContextServerInterceptor();
        OrgContext.clear();
    }

    @AfterEach
    void tearDown() {
        OrgContext.clear();
    }

    @SuppressWarnings("unchecked")
    private <ReqT, RespT> ServerCall.Listener<ReqT> runIntercept(
            ServerCall.Listener<ReqT> delegate) {
        ServerCall<ReqT, RespT> call = mock(ServerCall.class);
        ServerCallHandler<ReqT, RespT> next = mock(ServerCallHandler.class);
        when(next.startCall(any(), any())).thenReturn(delegate);
        Metadata headers = new Metadata();
        headers.put(OrgContextServerInterceptor.ORG_ID_KEY, "org-123");
        headers.put(OrgContextServerInterceptor.USER_ID_KEY, "user-456");
        return interceptor.interceptCall(call, headers, next);
    }

    @Test
    void onHalfClose_appliesOrgAndUserContextToHandlerThread() {
        final String[] seen = new String[2];
        ServerCall.Listener<Object> delegate = new ServerCall.Listener<>() {
            @Override
            public void onHalfClose() {
                seen[0] = OrgContext.getOrgId();
                seen[1] = OrgContext.getUserId();
            }
        };
        ServerCall.Listener<Object> listener = runIntercept(delegate);

        listener.onHalfClose();

        assertEquals("org-123", seen[0]);
        assertEquals("user-456", seen[1]);
    }

    @Test
    void onHalfClose_clearsContextAfterHandlerReturns() {
        ServerCall.Listener<Object> delegate = new ServerCall.Listener<>() {
            @Override
            public void onHalfClose() {
                // handler body runs with context applied
                assertEquals("org-123", OrgContext.getOrgId());
            }
        };
        ServerCall.Listener<Object> listener = runIntercept(delegate);

        listener.onHalfClose();

        assertNull(OrgContext.getOrgId());
        assertNull(OrgContext.getUserId());
    }

    @Test
    void onMessage_appliesAndClearsContext() {
        final String[] seen = new String[1];
        Object message = new Object();
        ServerCall.Listener<Object> delegate = new ServerCall.Listener<>() {
            @Override
            public void onMessage(Object msg) {
                seen[0] = OrgContext.getOrgId();
            }
        };
        ServerCall.Listener<Object> listener = runIntercept(delegate);

        listener.onMessage(message);

        assertEquals("org-123", seen[0]);
        assertNull(OrgContext.getOrgId());
    }

    @Test
    void blankMetadata_leavesContextUnset() {
        ServerCall<Object, Object> call = mock(ServerCall.class);
        ServerCallHandler<Object, Object> next = mock(ServerCallHandler.class);
        when(next.startCall(any(), any())).thenReturn(new ServerCall.Listener<>() {});
        Metadata headers = new Metadata();
        headers.put(OrgContextServerInterceptor.ORG_ID_KEY, "   ");

        ServerCall.Listener<Object> listener = interceptor.interceptCall(call, headers, next);

        listener.onHalfClose();
        assertNull(OrgContext.getOrgId());
        assertFalse(listener == null);
    }

    @Test
    void onCancel_and_onComplete_clearContext() {
        ServerCall.Listener<Object> delegate = mock(ServerCall.Listener.class);
        ServerCall.Listener<Object> listener = runIntercept(delegate);

        listener.onCancel();
        assertNull(OrgContext.getOrgId());

        listener.onComplete();
        assertNull(OrgContext.getOrgId());
    }

    @Test
    void contextSetBeforeIntercept_isClearedNotLeaked() {
        final String[] seen = new String[1];
        ServerCall.Listener<Object> delegate = new ServerCall.Listener<>() {
            @Override
            public void onHalfClose() {
                seen[0] = OrgContext.getOrgId();
            }
        };
        ServerCall.Listener<Object> listener = runIntercept(delegate);

        OrgContext.setOrgId("stale-org");
        listener.onHalfClose();

        // Handler thread gets the request's org, not the stale ThreadLocal value
        assertEquals("org-123", seen[0]);
    }

    @Test
    void requestWithoutMetadata_neverInheritsStaleOrgFromThread() {
        OrgContext.setOrgId("stale-org");
        OrgContext.setUserId("stale-user");
        ServerCall<Object, Object> call = mock(ServerCall.class);
        ServerCallHandler<Object, Object> next = mock(ServerCallHandler.class);
        ServerCall.Listener<Object> delegate = new ServerCall.Listener<>() {
            @Override
            public void onHalfClose() {
                // must NOT see the previous call's org
                assertNull(OrgContext.getOrgId());
                assertNull(OrgContext.getUserId());
            }
        };
        when(next.startCall(any(), any())).thenReturn(delegate);

        ServerCall.Listener<Object> listener =
                interceptor.interceptCall(call, new Metadata(), next);
        listener.onHalfClose();

        assertNull(OrgContext.getOrgId());
    }
}
