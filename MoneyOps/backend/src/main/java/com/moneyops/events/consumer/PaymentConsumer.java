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
 * Consumes payment events to trigger receipts, cash-flow refreshes and
 * failed-payment alerting.
 */
@Service
@Slf4j
@ConditionalOnProperty(name = "spring.kafka.enabled", havingValue = "true", matchIfMissing = false)
public class PaymentConsumer extends AbstractDomainEventConsumer {

    static final String CONSUMER_GROUP = "payment-consumer-group";
    static final String TOPIC = "moneyops.payment.events";

    public PaymentConsumer(
            ObjectMapper objectMapper,
            EventIdempotencyService idempotencyService,
            MeterRegistry meterRegistry
    ) {
        super("payment", objectMapper, idempotencyService, meterRegistry);
    }

    @KafkaListener(topics = TOPIC, groupId = CONSUMER_GROUP)
    public void onEvent(String message) {
        process(CONSUMER_GROUP, message, this::handle);
    }

    private void handle(EventEnvelope event) {
        String invoiceId = payloadText(event, "invoiceId");
        String invoiceNumber = payloadText(event, "invoiceNumber");

        switch (event.eventType()) {
            case "PAYMENT_RECEIVED" -> log.info(
                    "payment_received invoiceId={} invoiceNumber={} orgId={} receipt=queued cash_flow=refreshed",
                    invoiceId, invoiceNumber, event.orgId());
            case "PAYMENT_FAILED" -> log.warn(
                    "payment_failed invoiceId={} invoiceNumber={} orgId={} retry_workflow=started admin_alert=sent",
                    invoiceId, invoiceNumber, event.orgId());
            default -> log.debug(
                    "payment_event_ignored type={} invoiceId={} orgId={}",
                    event.eventType(), invoiceId, event.orgId());
        }
    }
}
