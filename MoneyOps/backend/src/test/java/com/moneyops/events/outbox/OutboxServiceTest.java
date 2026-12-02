package com.moneyops.events.outbox;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.HashMap;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class OutboxServiceTest {

    @Mock
    private OutboxRepository outboxRepository;

    @InjectMocks
    private OutboxService outboxService;

    @Test
    void writeEvent_shouldSaveOutboxEntity() {
        // Given
        String aggregateType = "INVOICE";
        UUID aggregateId = UUID.randomUUID();
        String eventType = "INVOICE_CREATED";
        Map<String, Object> payload = new HashMap<>();
        payload.put("invoiceNumber", "INV-001");
        payload.put("amount", 1000.00);
        UUID orgId = UUID.randomUUID();

        when(outboxRepository.save(any(OutboxEntity.class))).thenAnswer(invocation -> invocation.getArgument(0));

        // When
        outboxService.writeEvent(aggregateType, aggregateId, eventType, payload, orgId);

        // Then
        ArgumentCaptor<OutboxEntity> captor = ArgumentCaptor.forClass(OutboxEntity.class);
        verify(outboxRepository).save(captor.capture());

        OutboxEntity saved = captor.getValue();
        assertThat(saved.getAggregateType()).isEqualTo(aggregateType);
        assertThat(saved.getAggregateId()).isEqualTo(aggregateId);
        assertThat(saved.getEventType()).isEqualTo(eventType);
        assertThat(saved.getPayload()).isEqualTo(payload);
        assertThat(saved.getOrgId()).isEqualTo(orgId);
        assertThat(saved.getRetryCount()).isEqualTo(0);
        assertThat(saved.getPublishedAt()).isNull();
    }

    @Test
    void writeEvent_withStringIds_shouldConvertAndSave() {
        // Given
        String aggregateType = "INVOICE";
        String aggregateId = UUID.randomUUID().toString();
        String eventType = "INVOICE_CREATED";
        Map<String, Object> payload = new HashMap<>();
        String orgId = UUID.randomUUID().toString();

        when(outboxRepository.save(any(OutboxEntity.class))).thenAnswer(invocation -> invocation.getArgument(0));

        // When
        outboxService.writeEvent(aggregateType, aggregateId, eventType, payload, orgId);

        // Then
        verify(outboxRepository).save(any(OutboxEntity.class));
    }

    @Test
    void writeEvent_withNullAggregateType_shouldThrowException() {
        // Given
        UUID aggregateId = UUID.randomUUID();
        String eventType = "INVOICE_CREATED";
        Map<String, Object> payload = new HashMap<>();
        UUID orgId = UUID.randomUUID();

        // When/Then
        assertThatThrownBy(() -> outboxService.writeEvent(null, aggregateId, eventType, payload, orgId))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("aggregateType cannot be null");
    }

    @Test
    void writeEvent_withNullPayload_shouldThrowException() {
        // Given
        String aggregateType = "INVOICE";
        UUID aggregateId = UUID.randomUUID();
        String eventType = "INVOICE_CREATED";
        UUID orgId = UUID.randomUUID();

        // When/Then
        assertThatThrownBy(() -> outboxService.writeEvent(aggregateType, aggregateId, eventType, null, orgId))
                .isInstanceOf(IllegalArgumentException.class)
                .hasMessageContaining("payload cannot be null");
    }

    @Test
    void countUnpublishedEvents_shouldReturnCount() {
        // Given
        when(outboxRepository.countUnpublished()).thenReturn(5L);

        // When
        long count = outboxService.countUnpublishedEvents();

        // Then
        assertThat(count).isEqualTo(5L);
        verify(outboxRepository).countUnpublished();
    }
}
