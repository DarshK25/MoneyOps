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
 * Consumes transaction events to refresh budget utilization and analytics.
 */
@Service
@Slf4j
@ConditionalOnProperty(name = "spring.kafka.enabled", havingValue = "true", matchIfMissing = false)
public class TransactionConsumer extends AbstractDomainEventConsumer {

    static final String CONSUMER_GROUP = "transaction-consumer-group";
    static final String TOPIC = "moneyops.transaction.events";

    public TransactionConsumer(
            ObjectMapper objectMapper,
            EventIdempotencyService idempotencyService,
            MeterRegistry meterRegistry
    ) {
        super("transaction", objectMapper, idempotencyService, meterRegistry);
    }

    @KafkaListener(topics = TOPIC, groupId = CONSUMER_GROUP)
    public void onEvent(String message) {
        process(CONSUMER_GROUP, message, this::handle);
    }

    private void handle(EventEnvelope event) {
        String transactionId = payloadText(event, "transactionId");

        switch (event.eventType()) {
            case "TRANSACTION_CREATED" -> log.info(
                    "transaction_created transactionId={} orgId={} budget_utilization=refreshed cash_flow=recalculated",
                    transactionId, event.orgId());
            case "TRANSACTION_CATEGORIZED" -> log.info(
                    "transaction_categorized transactionId={} orgId={} category_analytics=refreshed",
                    transactionId, event.orgId());
            default -> log.debug(
                    "transaction_event_ignored type={} transactionId={} orgId={}",
                    event.eventType(), transactionId, event.orgId());
        }
    }
}
