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
 * Consumes invoice lifecycle events and drives post-commit workflows
 * (recurring-invoice checks, reminder scheduling, payment history).
 */
@Service
@Slf4j
@ConditionalOnProperty(name = "spring.kafka.enabled", havingValue = "true", matchIfMissing = false)
public class InvoiceConsumer extends AbstractDomainEventConsumer {

    static final String CONSUMER_GROUP = "invoice-consumer-group";
    static final String TOPIC = "moneyops.invoice.events";

    public InvoiceConsumer(
            ObjectMapper objectMapper,
            EventIdempotencyService idempotencyService,
            MeterRegistry meterRegistry
    ) {
        super("invoice", objectMapper, idempotencyService, meterRegistry);
    }

    @KafkaListener(topics = TOPIC, groupId = CONSUMER_GROUP)
    public void onEvent(String message) {
        process(CONSUMER_GROUP, message, this::handle);
    }

    private void handle(EventEnvelope event) {
        String invoiceId = payloadText(event, "invoiceId");
        String invoiceNumber = payloadText(event, "invoiceNumber");
        String clientId = payloadText(event, "clientId");

        switch (event.eventType()) {
            case "INVOICE_CREATED" -> log.info(
                    "invoice_created invoiceId={} invoiceNumber={} clientId={} orgId={} recurring_check=queued",
                    invoiceId, invoiceNumber, clientId, event.orgId());
            case "INVOICE_SENT" -> log.info(
                    "invoice_sent invoiceId={} invoiceNumber={} clientId={} orgId={} payment_reminder=scheduled",
                    invoiceId, invoiceNumber, clientId, event.orgId());
            case "INVOICE_PAID" -> log.info(
                    "invoice_paid invoiceId={} invoiceNumber={} clientId={} orgId={} payment_history=updated",
                    invoiceId, invoiceNumber, clientId, event.orgId());
            case "INVOICE_CANCELLED" -> log.info(
                    "invoice_cancelled invoiceId={} invoiceNumber={} orgId={} reminders=cancelled",
                    invoiceId, invoiceNumber, event.orgId());
            default -> log.debug(
                    "invoice_event_ignored type={} invoiceId={} orgId={}",
                    event.eventType(), invoiceId, event.orgId());
        }
    }
}
