package com.moneyops.events.outbox;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.data.domain.PageRequest;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * Background worker that polls the outbox table and publishes events to Kafka.
 * Runs every 5 seconds to minimize publishing lag.
 * Only active when Kafka is enabled.
 */
@Slf4j
@Component
@RequiredArgsConstructor
@ConditionalOnProperty(name = "spring.kafka.enabled", havingValue = "true", matchIfMissing = false)
public class OutboxPublisherWorker {

    private final OutboxRepository outboxRepository;
    private final KafkaTemplate<String, String> kafkaTemplate;
    private final ObjectMapper objectMapper;

    // Topic mapping: aggregate type -> Kafka topic
    private static final String TOPIC_INVOICE_EVENTS = "moneyops.invoice.events";
    private static final String TOPIC_PAYMENT_EVENTS = "moneyops.payment.events";
    private static final String TOPIC_CLIENT_EVENTS = "moneyops.client.events";
    private static final String TOPIC_TRANSACTION_EVENTS = "moneyops.transaction.events";

    /**
     * Poll outbox and publish events every 5 seconds.
     * Process up to 100 events per batch.
     */
    @Scheduled(fixedDelay = 5000, initialDelay = 10000)
    public void publishPendingEvents() {
        try {
            List<OutboxEntity> events = outboxRepository.findRetryableEvents(PageRequest.of(0, 100));
            
            if (events.isEmpty()) {
                return;
            }

            log.info("Publishing {} outbox events", events.size());
            
            int successCount = 0;
            int failureCount = 0;

            for (OutboxEntity event : events) {
                try {
                    publishEvent(event);
                    successCount++;
                } catch (Exception e) {
                    failureCount++;
                    log.error("Failed to publish outbox event {}: {}", event.getId(), e.getMessage(), e);
                    // Error already handled and recorded within publishEvent()
                }
            }

            log.info("Outbox publishing complete: {} succeeded, {} failed", successCount, failureCount);
        } catch (Exception e) {
            log.error("Outbox publisher worker encountered error: {}", e.getMessage(), e);
        }
    }

    /**
     * Publish a single outbox event to Kafka.
     * Uses synchronous publishing to ensure database state updates occur within transaction boundary.
     */
    @Transactional
    protected void publishEvent(OutboxEntity event) {
        String topic = getTopicForAggregateType(event.getAggregateType());
        String key = event.getAggregateId().toString();
        String payload = serializeEnvelope(event);

        try {
            // Publish to Kafka synchronously with 5-second timeout
            kafkaTemplate.send(topic, key, payload).get(5, java.util.concurrent.TimeUnit.SECONDS);
            
            // Mark as published in database (within same transaction)
            event.markPublished(topic);
            outboxRepository.save(event);
            
            log.debug("Published outbox event {} to topic {}", event.getId(), topic);
        } catch (Exception ex) {
            // Handle Kafka publishing failure
            log.error("Kafka send failed for outbox event {}: {}", event.getId(), ex.getMessage());
            
            try {
                event.recordFailure(ex.getMessage());
                outboxRepository.save(event);
                
                if (!event.canRetry()) {
                    log.error("Outbox event {} exceeded max retry count ({}), moving to DLT", 
                            event.getId(), event.getRetryCount());
                    // TODO: Implement dead letter topic (DLT) forwarding in GAP-003
                }
            } catch (Exception dbEx) {
                log.error("CRITICAL: Failed to record Kafka failure for event {}: {}", 
                        event.getId(), dbEx.getMessage(), dbEx);
                // Re-throw to prevent event from being marked as processed
                throw new RuntimeException("Failed to record event failure", dbEx);
            }
        }
    }

    /**
     * Map aggregate type to Kafka topic.
     */
    private String getTopicForAggregateType(String aggregateType) {
        return switch (aggregateType.toUpperCase()) {
            case "INVOICE" -> TOPIC_INVOICE_EVENTS;
            case "PAYMENT" -> TOPIC_PAYMENT_EVENTS;
            case "CLIENT" -> TOPIC_CLIENT_EVENTS;
            case "TRANSACTION" -> TOPIC_TRANSACTION_EVENTS;
            default -> throw new IllegalArgumentException("Unknown aggregate type: " + aggregateType);
        };
    }

    /**
     * Serialize the outbox row into the consumer wire envelope. The envelope
     * carries the outbox id as a stable eventId so consumers can deduplicate.
     */
    private String serializeEnvelope(OutboxEntity event) {
        try {
            Map<String, Object> envelope = new LinkedHashMap<>();
            envelope.put("eventId", event.getId().toString());
            envelope.put("aggregateType", event.getAggregateType());
            envelope.put("aggregateId", event.getAggregateId().toString());
            envelope.put("eventType", event.getEventType());
            envelope.put("orgId", event.getOrgId().toString());
            envelope.put("occurredAt", event.getCreatedAt() != null ? event.getCreatedAt().toString() : null);
            envelope.put("payload", event.getPayload());
            return objectMapper.writeValueAsString(envelope);
        } catch (JsonProcessingException e) {
            log.error("Failed to serialize outbox envelope: {}", e.getMessage());
            return "{}";
        }
    }
}
