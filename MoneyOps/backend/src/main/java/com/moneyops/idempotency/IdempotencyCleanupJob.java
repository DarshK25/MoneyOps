package com.moneyops.idempotency;

import com.moneyops.idempotency.service.IdempotencyService;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

/**
 * Removes expired idempotency records so the table does not grow without bound.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class IdempotencyCleanupJob {

    private final IdempotencyService idempotencyService;

    @Scheduled(fixedDelayString = "${idempotency.cleanup.interval-ms:3600000}")
    public void cleanupExpiredKeys() {
        int removed = idempotencyService.cleanupExpired();
        if (removed > 0) {
            log.info("idempotency_cleanup removed={}", removed);
        }
    }
}
