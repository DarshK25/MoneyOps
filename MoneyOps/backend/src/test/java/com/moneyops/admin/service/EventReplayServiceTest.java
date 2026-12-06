package com.moneyops.admin.service;

import com.moneyops.admin.dto.EventReplayResult;
import com.moneyops.events.outbox.OutboxEntity;
import com.moneyops.events.outbox.OutboxRepository;
import com.moneyops.shared.exceptions.BusinessRuleException;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.UUID;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

class EventReplayServiceTest {

    private final OutboxRepository repository = mock(OutboxRepository.class);
    private final EventReplayService service = new EventReplayService(repository);

    @Test
    void replayQueuesNewOutboxCopiesWithNewIds() {
        UUID orgId = UUID.randomUUID();
        UUID aggregateId = UUID.randomUUID();
        LocalDateTime from = LocalDateTime.now().minusHours(2);
        LocalDateTime to = LocalDateTime.now();
        OutboxEntity original = OutboxEntity.builder()
                .id(UUID.randomUUID())
                .aggregateType("INVOICE")
                .aggregateId(aggregateId)
                .eventType("INVOICE_CREATED")
                .payload(Map.of("invoiceId", aggregateId.toString()))
                .orgId(orgId)
                .createdAt(from.plusMinutes(10))
                .publishedAt(from.plusMinutes(11))
                .retryCount(0)
                .build();
        when(repository.findByPublishedAtIsNotNullAndOrgIdAndCreatedAtBetweenOrderByCreatedAtAsc(
                orgId, from, to)).thenReturn(List.of(original));

        EventReplayResult result = service.replay(orgId, from, to, false);

        assertThat(result.matched()).isEqualTo(1);
        assertThat(result.replayed()).isEqualTo(1);
        assertThat(result.dryRun()).isFalse();

        @SuppressWarnings("unchecked")
        ArgumentCaptor<List<OutboxEntity>> captor = ArgumentCaptor.forClass(List.class);
        verify(repository).saveAll(captor.capture());
        OutboxEntity copy = captor.getValue().get(0);
        assertThat(copy.getId()).isNull();
        assertThat(copy.getPublishedAt()).isNull();
        assertThat(copy.getRetryCount()).isZero();
        assertThat(copy.getAggregateId()).isEqualTo(aggregateId);
        assertThat(copy.getPayload()).isEqualTo(original.getPayload());
        assertThat(copy.getOrgId()).isEqualTo(orgId);
    }

    @Test
    void dryRunDoesNotWriteCopies() {
        UUID orgId = UUID.randomUUID();
        LocalDateTime from = LocalDateTime.now().minusHours(1);
        LocalDateTime to = LocalDateTime.now();
        OutboxEntity original = OutboxEntity.builder()
                .aggregateType("PAYMENT")
                .aggregateId(UUID.randomUUID())
                .eventType("PAYMENT_RECORDED")
                .payload(Map.of())
                .orgId(orgId)
                .createdAt(from)
                .publishedAt(from)
                .build();
        when(repository.findByPublishedAtIsNotNullAndOrgIdAndCreatedAtBetweenOrderByCreatedAtAsc(
                orgId, from, to)).thenReturn(List.of(original));

        EventReplayResult result = service.replay(orgId, from, to, true);

        assertThat(result.matched()).isEqualTo(1);
        assertThat(result.replayed()).isZero();
        assertThat(result.dryRun()).isTrue();
        verify(repository, never()).saveAll(any());
    }

    @Test
    void replayRejectsOversizedWindow() {
        UUID orgId = UUID.randomUUID();
        LocalDateTime from = LocalDateTime.now().minusDays(8);
        LocalDateTime to = LocalDateTime.now();

        assertThatThrownBy(() -> service.replay(orgId, from, to, false))
                .isInstanceOf(BusinessRuleException.class)
                .hasMessageContaining("7 days");
    }

    @Test
    void replayRequiresOrganization() {
        assertThatThrownBy(() -> service.replay(
                null, LocalDateTime.now().minusHours(1), LocalDateTime.now(), false))
                .isInstanceOf(BusinessRuleException.class)
                .hasMessageContaining("Organization");
    }
}
