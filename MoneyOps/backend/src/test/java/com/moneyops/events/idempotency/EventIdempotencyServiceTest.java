package com.moneyops.events.idempotency;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DataIntegrityViolationException;

import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class EventIdempotencyServiceTest {

    @Mock
    private ProcessedEventRepository repository;

    @InjectMocks
    private EventIdempotencyService service;

    @Test
    void isProcessedDelegatesToRepository() {
        when(repository.existsByEventIdAndConsumerGroup("evt-1", "group-1")).thenReturn(true);

        assertTrue(service.isProcessed("evt-1", "group-1"));
    }

    @Test
    void markProcessedStoresEventAndConsumerGroup() {
        when(repository.saveAndFlush(any(ProcessedEventEntity.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));

        service.markProcessed("evt-1", "group-1");

        ArgumentCaptor<ProcessedEventEntity> captor = ArgumentCaptor.forClass(ProcessedEventEntity.class);
        verify(repository).saveAndFlush(captor.capture());
        assertFalse(captor.getValue().getEventId().isBlank());
        assertTrue("evt-1".equals(captor.getValue().getEventId()));
        assertTrue("group-1".equals(captor.getValue().getConsumerGroup()));
    }

    @Test
    void duplicateInsertIsSwallowedAsAlreadyProcessed() {
        when(repository.saveAndFlush(any(ProcessedEventEntity.class)))
                .thenThrow(new DataIntegrityViolationException("duplicate"));

        service.markProcessed("evt-1", "group-1");
    }
}
