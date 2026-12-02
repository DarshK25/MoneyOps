package com.moneyops.idempotency.service;

import com.moneyops.idempotency.entity.IdempotencyRecord;
import com.moneyops.idempotency.repository.IdempotencyRecordRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.ArgumentCaptor;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.dao.DataIntegrityViolationException;

import java.time.LocalDateTime;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

@ExtendWith(MockitoExtension.class)
class IdempotencyServiceTest {

    @Mock
    private IdempotencyRecordRepository repository;

    @InjectMocks
    private IdempotencyService service;

    @Test
    void tryAcquireInsertsInProgressRecordAndReturnsTrue() {
        when(repository.saveAndFlush(any(IdempotencyRecord.class)))
                .thenAnswer(invocation -> invocation.getArgument(0));

        boolean acquired = service.tryAcquire("org-1", "user-1", "POST", "/api/invoices", "key-1", "hash-1");

        assertTrue(acquired);
        ArgumentCaptor<IdempotencyRecord> captor = ArgumentCaptor.forClass(IdempotencyRecord.class);
        verify(repository).saveAndFlush(captor.capture());
        IdempotencyRecord saved = captor.getValue();
        assertEquals("key-1", saved.getIdempotencyKey());
        assertEquals("org-1", saved.getOrgId());
        assertEquals("user-1", saved.getUserId());
        assertEquals("hash-1", saved.getRequestHash());
        assertNull(saved.getCompletedAt());
        assertTrue(saved.getExpiresAt().isAfter(LocalDateTime.now()));
    }

    @Test
    void tryAcquireReturnsFalseWhenKeyAlreadyExists() {
        when(repository.saveAndFlush(any(IdempotencyRecord.class)))
                .thenThrow(new DataIntegrityViolationException("duplicate key"));

        boolean acquired = service.tryAcquire("org-1", "user-1", "POST", "/api/invoices", "key-1", "hash-1");

        assertFalse(acquired);
    }

    @Test
    void completeStoresResponseOnExistingRecord() {
        IdempotencyRecord record = IdempotencyRecord.builder()
                .idempotencyKey("key-1").orgId("org-1").userId("user-1")
                .httpMethod("POST").requestPath("/api/invoices").requestHash("hash-1")
                .createdAt(LocalDateTime.now()).expiresAt(LocalDateTime.now().plusHours(1))
                .build();
        when(repository.findByOrgIdAndUserIdAndHttpMethodAndRequestPathAndIdempotencyKey(
                "org-1", "user-1", "POST", "/api/invoices", "key-1"))
                .thenReturn(Optional.of(record));

        service.complete("org-1", "user-1", "POST", "/api/invoices", "key-1",
                201, "{\"id\":\"inv-1\"}", "application/json");

        assertEquals(201, record.getResponseStatus());
        assertEquals("{\"id\":\"inv-1\"}", record.getResponseBody());
        assertNotNull(record.getCompletedAt());
        verify(repository).save(record);
    }

    @Test
    void hashRequestIsDeterministicAndBodySensitive() {
        String a = IdempotencyService.hashRequest("POST", "/api/invoices", "{\"amount\":10}");
        String b = IdempotencyService.hashRequest("POST", "/api/invoices", "{\"amount\":10}");
        String c = IdempotencyService.hashRequest("POST", "/api/invoices", "{\"amount\":11}");

        assertEquals(a, b);
        assertNotEquals(a, c);
        assertEquals(64, a.length());
    }
}
