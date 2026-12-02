package com.moneyops.events.consumer;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.moneyops.events.envelope.EventEnvelope;
import com.moneyops.events.idempotency.EventIdempotencyService;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import lombok.extern.slf4j.Slf4j;
import org.slf4j.MDC;
import org.springframework.util.StringUtils;

import java.util.function.Consumer;

/**
 * Shared plumbing for domain-event consumers: envelope parsing, org scoping,
 * per-consumer-group deduplication, metrics and correlation logging.
 *
 * <p>Processing order is check → handle → mark. Handlers must therefore be
 * idempotent, which is cheap here because they only update derived state or
 * emit notifications keyed by the event id.</p>
 */
@Slf4j
public abstract class AbstractDomainEventConsumer {

    private final String consumerName;
    private final ObjectMapper objectMapper;
    private final EventIdempotencyService idempotencyService;
    private final MeterRegistry meterRegistry;

    protected AbstractDomainEventConsumer(
            String consumerName,
            ObjectMapper objectMapper,
            EventIdempotencyService idempotencyService,
            MeterRegistry meterRegistry
    ) {
        this.consumerName = consumerName;
        this.objectMapper = objectMapper;
        this.idempotencyService = idempotencyService;
        this.meterRegistry = meterRegistry;
    }

    protected void process(String consumerGroup, String message, Consumer<EventEnvelope> handler) {
        EventEnvelope envelope;
        try {
            envelope = EventEnvelope.parse(objectMapper, message);
        } catch (Exception e) {
            increment("failed", "unknown");
            throw new IllegalArgumentException("Malformed domain event", e);
        }

        if (!StringUtils.hasText(envelope.orgId())) {
            increment("failed", envelope.eventType());
            throw new IllegalArgumentException(
                    "Domain event " + envelope.eventId() + " is missing orgId");
        }

        if (idempotencyService.isProcessed(envelope.eventId(), consumerGroup)) {
            increment("duplicate", envelope.eventType());
            log.info("event_duplicate consumer={} eventId={} type={} orgId={}",
                    consumerName, envelope.eventId(), envelope.eventType(), envelope.orgId());
            return;
        }

        MDC.put("event_id", envelope.eventId());
        MDC.put("org_id", envelope.orgId());
        try {
            handler.accept(envelope);
            idempotencyService.markProcessed(envelope.eventId(), consumerGroup);
            increment("consumed", envelope.eventType());
            log.info("event_consumed consumer={} eventId={} type={} orgId={} aggregateId={}",
                    consumerName, envelope.eventId(), envelope.eventType(),
                    envelope.orgId(), envelope.aggregateId());
        } catch (RuntimeException e) {
            increment("failed", envelope.eventType());
            log.error("event_failed consumer={} eventId={} type={} orgId={} error={}",
                    consumerName, envelope.eventId(), envelope.eventType(),
                    envelope.orgId(), e.getMessage(), e);
            throw e;
        } finally {
            MDC.remove("event_id");
            MDC.remove("org_id");
        }
    }

    /** Reads a payload field, falling back to the envelope aggregate id. */
    protected static String payloadText(EventEnvelope envelope, String field) {
        JsonNode payload = envelope.payload();
        if (payload != null) {
            JsonNode value = payload.get(field);
            if (value != null && !value.isNull()) {
                return value.asText();
            }
        }
        return envelope.aggregateId();
    }

    private void increment(String outcome, String eventType) {
        Counter.builder("moneyops.events.processed")
                .description("Domain events handled by Kafka consumers")
                .tag("consumer", consumerName)
                .tag("outcome", outcome)
                .tag("event_type", eventType == null ? "UNKNOWN" : eventType)
                .register(meterRegistry)
                .increment();
    }
}
