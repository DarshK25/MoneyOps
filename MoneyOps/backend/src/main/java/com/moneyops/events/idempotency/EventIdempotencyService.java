package com.moneyops.events.idempotency;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;

/**
 * Tracks which domain events each consumer group has already handled so that
 * Kafka's at-least-once delivery does not produce duplicate side effects.
 */
@Service
@RequiredArgsConstructor
@Slf4j
public class EventIdempotencyService {

    private final ProcessedEventRepository repository;

    public boolean isProcessed(String eventId, String consumerGroup) {
        return repository.existsByEventIdAndConsumerGroup(eventId, consumerGroup);
    }

    /**
     * Records an event as handled. A concurrent duplicate insert loses the
     * unique-constraint race and is treated as already-processed, not an error.
     */
    public void markProcessed(String eventId, String consumerGroup) {
        try {
            repository.saveAndFlush(ProcessedEventEntity.builder()
                    .eventId(eventId)
                    .consumerGroup(consumerGroup)
                    .processedAt(LocalDateTime.now())
                    .build());
        } catch (DataIntegrityViolationException alreadyProcessed) {
            log.debug("Event {} already marked processed for group {}", eventId, consumerGroup);
        }
    }

    @Transactional
    @Scheduled(fixedDelayString = "${events.idempotency.cleanup.interval-ms:86400000}")
    public void cleanupExpired() {
        int removed = repository.deleteOlderThan(LocalDateTime.now().minusDays(7));
        if (removed > 0) {
            log.info("processed_event_cleanup removed={}", removed);
        }
    }
}
