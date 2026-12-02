package com.moneyops.events.outbox;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.Map;
import java.util.UUID;

/**
 * Service for writing events to the transactional outbox.
 * This service must be called within an existing transaction to ensure atomicity.
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class OutboxService {

    private final OutboxRepository outboxRepository;

    /**
     * Write an event to the outbox within the current transaction.
     * The event will be published asynchronously by OutboxPublisherWorker.
     *
     * @param aggregateType Entity type (INVOICE, PAYMENT, CLIENT, TRANSACTION)
     * @param aggregateId Entity ID
     * @param eventType Event type (INVOICE_CREATED, INVOICE_PAID, etc.)
     * @param payload Event payload (will be serialized to JSON)
     * @param orgId Organization ID for multi-tenancy
     */
    @Transactional
    public void writeEvent(String aggregateType, UUID aggregateId, String eventType, Map<String, Object> payload, UUID orgId) {
        if (aggregateType == null || aggregateType.isBlank()) {
            throw new IllegalArgumentException("aggregateType cannot be null or empty");
        }
        if (aggregateId == null) {
            throw new IllegalArgumentException("aggregateId cannot be null");
        }
        if (eventType == null || eventType.isBlank()) {
            throw new IllegalArgumentException("eventType cannot be null or empty");
        }
        if (payload == null) {
            throw new IllegalArgumentException("payload cannot be null");
        }
        if (orgId == null) {
            throw new IllegalArgumentException("orgId cannot be null");
        }

        OutboxEntity outboxEvent = OutboxEntity.builder()
                .aggregateType(aggregateType)
                .aggregateId(aggregateId)
                .eventType(eventType)
                .payload(payload)
                .orgId(orgId)
                .build();

        outboxRepository.save(outboxEvent);
        
        log.debug("Outbox event written: type={}, eventType={}, aggregateId={}", 
                aggregateType, eventType, aggregateId);
    }

    /**
     * Write an event to the outbox with String aggregate ID (for convenience).
     */
    @Transactional
    public void writeEvent(String aggregateType, String aggregateId, String eventType, Map<String, Object> payload, String orgId) {
        writeEvent(
                aggregateType,
                UUID.fromString(aggregateId),
                eventType,
                payload,
                UUID.fromString(orgId)
        );
    }

    /**
     * Get count of unpublished events (for monitoring).
     */
    public long countUnpublishedEvents() {
        return outboxRepository.countUnpublished();
    }
}
