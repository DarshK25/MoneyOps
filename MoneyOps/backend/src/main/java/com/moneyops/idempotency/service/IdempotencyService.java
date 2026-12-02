package com.moneyops.idempotency.service;

import com.moneyops.idempotency.entity.IdempotencyRecord;
import com.moneyops.idempotency.repository.IdempotencyRecordRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.HexFormat;
import java.util.Optional;

/**
 * Application-level idempotency store for financial mutations.
 *
 * <p>Lifecycle:
 * <ol>
 *   <li>{@link #tryAcquire} inserts an in-progress row. The unique constraint
 *       guarantees only one concurrent caller wins.</li>
 *   <li>{@link #complete} stores the response so retries replay it.</li>
 *   <li>{@link #release} removes the row if the request failed, allowing a
 *       legitimate retry.</li>
 * </ol>
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class IdempotencyService {

    public static final Duration DEFAULT_TTL = Duration.ofHours(24);

    private final IdempotencyRecordRepository repository;

    public Optional<IdempotencyRecord> find(String orgId, String userId, String method,
                                            String path, String key) {
        return repository.findByOrgIdAndUserIdAndHttpMethodAndRequestPathAndIdempotencyKey(
                normalize(orgId), normalize(userId), method, path, key);
    }

    /**
     * Atomically claims the idempotency key. Returns {@code true} when this caller
     * owns the key and should execute the request; {@code false} when a record
     * already exists (completed or in progress).
     */
    public boolean tryAcquire(String orgId, String userId, String method, String path,
                              String key, String requestHash) {
        LocalDateTime now = LocalDateTime.now();
        IdempotencyRecord record = IdempotencyRecord.builder()
                .idempotencyKey(key)
                .orgId(normalize(orgId))
                .userId(normalize(userId))
                .httpMethod(method)
                .requestPath(path)
                .requestHash(requestHash)
                .createdAt(now)
                .expiresAt(now.plus(DEFAULT_TTL))
                .build();
        try {
            // saveAndFlush runs in its own transaction; a unique-constraint violation
            // rolls back only this insert and surfaces as DataIntegrityViolationException.
            repository.saveAndFlush(record);
            return true;
        } catch (DataIntegrityViolationException conflict) {
            log.debug("Idempotency key already claimed: method={} path={} key={}", method, path, key);
            return false;
        }
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void complete(String orgId, String userId, String method, String path, String key,
                         int status, String body, String contentType) {
        repository.findByOrgIdAndUserIdAndHttpMethodAndRequestPathAndIdempotencyKey(
                        normalize(orgId), normalize(userId), method, path, key)
                .ifPresent(record -> {
                    record.setResponseStatus(status);
                    record.setResponseBody(body);
                    record.setResponseContentType(contentType);
                    record.setCompletedAt(LocalDateTime.now());
                    repository.save(record);
                });
    }

    @Transactional(propagation = Propagation.REQUIRES_NEW)
    public void release(String orgId, String userId, String method, String path, String key) {
        repository.findByOrgIdAndUserIdAndHttpMethodAndRequestPathAndIdempotencyKey(
                        normalize(orgId), normalize(userId), method, path, key)
                .ifPresent(repository::delete);
    }

    @Transactional
    public int cleanupExpired() {
        return repository.deleteExpired(LocalDateTime.now());
    }

    public static String hashRequest(String method, String path, String body) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            String material = method + "\n" + path + "\n" + (body == null ? "" : body);
            return HexFormat.of().formatHex(digest.digest(material.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 not available", e);
        }
    }

    private static String normalize(String value) {
        return value == null ? "" : value;
    }
}
