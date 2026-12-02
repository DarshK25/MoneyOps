package com.moneyops.events.consumer;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.moneyops.events.idempotency.EventIdempotencyService;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

import java.util.LinkedHashMap;
import java.util.Map;

import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.anyString;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class DomainEventConsumerTest {

    private final ObjectMapper objectMapper = new ObjectMapper();
    private final SimpleMeterRegistry meterRegistry = new SimpleMeterRegistry();
    private EventIdempotencyService idempotencyService;

    @BeforeEach
    void setUp() {
        idempotencyService = mock(EventIdempotencyService.class);
    }

    @Test
    void invoiceConsumerHandlesCreatedEventOnce() {
        when(idempotencyService.isProcessed("evt-1", InvoiceConsumer.CONSUMER_GROUP)).thenReturn(false);
        InvoiceConsumer consumer = new InvoiceConsumer(objectMapper, idempotencyService, meterRegistry);

        consumer.onEvent(envelope("evt-1", "INVOICE_CREATED", "org-1"));

        verify(idempotencyService).markProcessed("evt-1", InvoiceConsumer.CONSUMER_GROUP);
    }

    @Test
    void paymentConsumerHandlesPaymentReceived() {
        when(idempotencyService.isProcessed(anyString(), anyString())).thenReturn(false);
        PaymentConsumer consumer = new PaymentConsumer(objectMapper, idempotencyService, meterRegistry);

        consumer.onEvent(envelope("evt-2", "PAYMENT_RECEIVED", "org-1"));

        verify(idempotencyService).markProcessed("evt-2", PaymentConsumer.CONSUMER_GROUP);
    }

    @Test
    void clientConsumerHandlesDeletedEvent() {
        when(idempotencyService.isProcessed(anyString(), anyString())).thenReturn(false);
        ClientConsumer consumer = new ClientConsumer(objectMapper, idempotencyService, meterRegistry);

        consumer.onEvent(envelope("evt-3", "CLIENT_DELETED", "org-1"));

        verify(idempotencyService).markProcessed("evt-3", ClientConsumer.CONSUMER_GROUP);
    }

    @Test
    void transactionConsumerHandlesCreatedEvent() {
        when(idempotencyService.isProcessed(anyString(), anyString())).thenReturn(false);
        TransactionConsumer consumer = new TransactionConsumer(objectMapper, idempotencyService, meterRegistry);

        consumer.onEvent(envelope("evt-4", "TRANSACTION_CREATED", "org-1"));

        verify(idempotencyService).markProcessed("evt-4", TransactionConsumer.CONSUMER_GROUP);
    }

    @Test
    void duplicateEventIsNotProcessedAgain() {
        when(idempotencyService.isProcessed("evt-1", InvoiceConsumer.CONSUMER_GROUP)).thenReturn(true);
        InvoiceConsumer consumer = new InvoiceConsumer(objectMapper, idempotencyService, meterRegistry);

        consumer.onEvent(envelope("evt-1", "INVOICE_CREATED", "org-1"));

        verify(idempotencyService, never()).markProcessed(anyString(), anyString());
    }

    @Test
    void eventWithoutOrgIsRejected() {
        InvoiceConsumer consumer = new InvoiceConsumer(objectMapper, idempotencyService, meterRegistry);

        assertThrows(IllegalArgumentException.class,
                () -> consumer.onEvent(envelope("evt-5", "INVOICE_CREATED", "")));
        verify(idempotencyService, never()).markProcessed(anyString(), anyString());
    }

    @Test
    void malformedJsonIsRejected() {
        InvoiceConsumer consumer = new InvoiceConsumer(objectMapper, idempotencyService, meterRegistry);

        assertThrows(IllegalArgumentException.class, () -> consumer.onEvent("not-json"));
    }

    private String envelope(String eventId, String eventType, String orgId) {
        Map<String, Object> payload = new LinkedHashMap<>();
        payload.put("invoiceId", "inv-1");
        payload.put("clientId", "client-1");
        payload.put("orgId", orgId);

        Map<String, Object> envelope = new LinkedHashMap<>();
        envelope.put("eventId", eventId);
        envelope.put("aggregateType", "INVOICE");
        envelope.put("aggregateId", "agg-1");
        envelope.put("eventType", eventType);
        envelope.put("orgId", orgId);
        envelope.put("occurredAt", "2026-12-02T10:00:00");
        envelope.put("payload", payload);
        try {
            return objectMapper.writeValueAsString(envelope);
        } catch (Exception e) {
            throw new IllegalStateException(e);
        }
    }
}
