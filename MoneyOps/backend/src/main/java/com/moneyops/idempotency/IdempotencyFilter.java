package com.moneyops.idempotency;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.moneyops.idempotency.entity.IdempotencyRecord;
import com.moneyops.idempotency.service.IdempotencyService;
import com.moneyops.shared.utils.OrgContext;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.http.MediaType;
import org.springframework.util.StringUtils;
import org.springframework.web.filter.OncePerRequestFilter;
import org.springframework.web.util.ContentCachingResponseWrapper;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.Optional;
import java.util.Set;

/**
 * Replays the stored response for a repeated {@code Idempotency-Key} instead of
 * executing a financial mutation twice. Runs after authentication so the
 * request is scoped to the authenticated user and organization.
 */
@Slf4j
@RequiredArgsConstructor
public class IdempotencyFilter extends OncePerRequestFilter {

    public static final String HEADER = "Idempotency-Key";
    public static final String REPLAY_HEADER = "Idempotent-Replayed";

    private static final Set<String> MUTATING_METHODS = Set.of("POST", "PUT", "PATCH", "DELETE");
    private static final int MAX_CACHED_BODY_BYTES = 1_048_576; // 1 MiB
    private static final int MAX_KEY_LENGTH = 255;

    private final IdempotencyService idempotencyService;
    private final ObjectMapper objectMapper;

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        String method = request.getMethod();
        if (!MUTATING_METHODS.contains(method)) {
            return true;
        }
        String path = request.getRequestURI();
        if (!path.startsWith("/api/") || path.startsWith("/api/auth/")) {
            return true;
        }
        return !StringUtils.hasText(request.getHeader(HEADER));
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain filterChain) throws ServletException, IOException {
        String key = request.getHeader(HEADER).trim();
        if (key.length() > MAX_KEY_LENGTH) {
            writeJson(response, HttpServletResponse.SC_BAD_REQUEST,
                    "Idempotency-Key must be at most " + MAX_KEY_LENGTH + " characters");
            return;
        }

        CachedBodyHttpServletRequest cachedRequest = new CachedBodyHttpServletRequest(request);
        String method = request.getMethod();
        String path = request.getRequestURI();
        String orgId = OrgContext.getOrgId();
        String userId = OrgContext.getUserId();
        String requestHash = IdempotencyService.hashRequest(method, path, cachedRequest.getCachedBodyAsString());

        Optional<IdempotencyRecord> existing =
                idempotencyService.find(orgId, userId, method, path, key);
        if (existing.isPresent()) {
            replayOrConflict(response, existing.get(), requestHash);
            return;
        }

        boolean acquired = idempotencyService.tryAcquire(orgId, userId, method, path, key, requestHash);
        if (!acquired) {
            Optional<IdempotencyRecord> winner =
                    idempotencyService.find(orgId, userId, method, path, key);
            if (winner.isPresent()) {
                replayOrConflict(response, winner.get(), requestHash);
            } else {
                writeJson(response, HttpServletResponse.SC_CONFLICT,
                        "A request with this Idempotency-Key is already in progress");
            }
            return;
        }

        ContentCachingResponseWrapper cachedResponse = new ContentCachingResponseWrapper(response);
        try {
            filterChain.doFilter(cachedRequest, cachedResponse);

            int status = cachedResponse.getStatus();
            byte[] body = cachedResponse.getContentAsByteArray();
            String contentType = cachedResponse.getContentType();
            boolean cacheable = isCacheable(contentType, body.length);

            idempotencyService.complete(orgId, userId, method, path, key, status,
                    cacheable ? new String(body, StandardCharsets.UTF_8) : null, contentType);
            cachedResponse.copyBodyToResponse();
        } catch (Exception ex) {
            // Let the client retry a failed mutation with the same key.
            idempotencyService.release(orgId, userId, method, path, key);
            throw ex;
        }
    }

    private void replayOrConflict(HttpServletResponse response, IdempotencyRecord record,
                                  String requestHash) throws IOException {
        if (record.getCompletedAt() == null) {
            writeJson(response, HttpServletResponse.SC_CONFLICT,
                    "A request with this Idempotency-Key is already in progress");
            return;
        }
        if (record.getRequestHash() != null && !record.getRequestHash().equals(requestHash)) {
            writeJson(response, HttpServletResponse.SC_CONFLICT,
                    "Idempotency-Key was reused with a different request payload");
            return;
        }

        response.setHeader(REPLAY_HEADER, "true");
        int status = record.getResponseStatus() == null ? HttpServletResponse.SC_OK : record.getResponseStatus();
        response.setStatus(status);
        if (record.getResponseContentType() != null) {
            response.setContentType(record.getResponseContentType());
        }
        if (record.getResponseBody() != null) {
            response.getOutputStream().write(record.getResponseBody().getBytes(StandardCharsets.UTF_8));
        }
    }

    private boolean isCacheable(String contentType, int bodyLength) {
        if (bodyLength > MAX_CACHED_BODY_BYTES) {
            return false;
        }
        if (contentType == null) {
            return bodyLength == 0;
        }
        return contentType.contains(MediaType.APPLICATION_JSON_VALUE)
                || contentType.startsWith("text/");
    }

    private void writeJson(HttpServletResponse response, int status, String message) throws IOException {
        response.setStatus(status);
        response.setContentType(MediaType.APPLICATION_JSON_VALUE);
        objectMapper.writeValue(response.getWriter(), Map.of(
                "success", false,
                "message", message
        ));
    }
}
