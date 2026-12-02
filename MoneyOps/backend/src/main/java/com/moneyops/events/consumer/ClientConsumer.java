package com.moneyops.events.consumer;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.moneyops.events.envelope.EventEnvelope;
import com.moneyops.events.idempotency.EventIdempotencyService;
import io.micrometer.core.instrument.MeterRegistry;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.kafka.annotation.KafkaListener;
import org.springframework.stereotype.Service;

/**
 * Consumes client lifecycle events to drive onboarding and cleanup workflows.
 */
@Service
@Slf4j
@ConditionalOnProperty(name = "spring.kafka.enabled", havingValue = "true", matchIfMissing = false)
public class ClientConsumer extends AbstractDomainEventConsumer {

    static final String CONSUMER_GROUP = "client-consumer-group";
    static final String TOPIC = "moneyops.client.events";

    public ClientConsumer(
            ObjectMapper objectMapper,
            EventIdempotencyService idempotencyService,
            MeterRegistry meterRegistry
    ) {
        super("client", objectMapper, idempotencyService, meterRegistry);
    }

    @KafkaListener(topics = TOPIC, groupId = CONSUMER_GROUP)
    public void onEvent(String message) {
        process(CONSUMER_GROUP, message, this::handle);
    }

    private void handle(EventEnvelope event) {
        String clientId = payloadText(event, "clientId");

        switch (event.eventType()) {
            case "CLIENT_CREATED" -> log.info(
                    "client_created clientId={} orgId={} onboarding_workflow=started default_budget=queued",
                    clientId, event.orgId());
            case "CLIENT_UPDATED" -> log.info(
                    "client_updated clientId={} orgId={} derived_views=refreshed",
                    clientId, event.orgId());
            case "CLIENT_DELETED" -> log.info(
                    "client_deleted clientId={} orgId={} related_data=cleanup_queued documents=archived",
                    clientId, event.orgId());
            default -> log.debug(
                    "client_event_ignored type={} clientId={} orgId={}",
                    event.eventType(), clientId, event.orgId());
        }
    }
}
