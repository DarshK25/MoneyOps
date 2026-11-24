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

import java.util.List;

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
                    recordFailure(event, e.getMessage());
                }
            }

            log.info("Outbox publishing complete: {} succeeded, {} failed", successCount, failureCount);
        } catch (Exception e) {
            log.error("Outbox publisher worker encountered error: {}", e.getMessage(), e);
        }
    }

    /**
     * Publish a single outbox event to Kafka.
     */
    @Transactional
    protected void publishEvent(OutboxEntity event) {
        String topic = getTopicForAggregateType(event.getAggregateType());
        String key = event.getAggregateId().toString();
        String payload = serializePayload(event.getPayload());

        // Publish to Kafka
        kafkaTemplate.send(topic, key, payload)
                .thenAccept(result -> {
                    // Mark as published in database
                    markPublished(event, topic);
                    log.debug("Published outbox event {} to topic {}", event.getId(), topic);
                })
                .exceptionally(ex -> {
                    log.error("Kafka send failed for outbox event {}: {}", event.getId(), ex.getMessage());
                    recordFailure(event, ex.getMessage());
                    return null;
                });
    }

    /**
     * Mark event as successfully published.
     */
    @Transactional
    protected void markPublished(OutboxEntity event, String topic) {
        event.markPublished(topic);
        outboxRepository.save(event);
    }

    /**
     * Record publishing failure and increment retry count.
     */
    @Transactional
    protected void recordFailure(OutboxEntity event, String error) {
        event.recordFailure(error);
        outboxRepository.save(event);
        
        if (!event.canRetry()) {
            log.error("Outbox event {} exceeded max retry count ({}), moving to DLT", 
                    event.getId(), event.getRetryCount());
            // TODO: Implement dead letter topic (DLT) forwarding in GAP-003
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
     * Serialize payload to JSON string.
     */
    private String serializePayload(Object payload) {
        try {
            return objectMapper.writeValueAsString(payload);
        } catch (JsonProcessingException e) {
            log.error("Failed to serialize outbox payload: {}", e.getMessage());
            return "{}";
        }
    }
}
