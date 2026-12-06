package com.moneyops.events.outbox;

import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.stereotype.Repository;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

@Repository
public interface OutboxRepository extends JpaRepository<OutboxEntity, UUID> {

    /**
     * Find unpublished outbox events, ordered by creation time (FIFO).
     * This query uses the idx_outbox_unpublished index for efficient retrieval.
     */
    @Query("SELECT o FROM OutboxEntity o WHERE o.publishedAt IS NULL ORDER BY o.createdAt ASC")
    List<OutboxEntity> findUnpublishedEvents(Pageable pageable);

    /**
     * Find events that failed publishing and can be retried (retry_count < 5).
     */
    @Query("SELECT o FROM OutboxEntity o WHERE o.publishedAt IS NULL AND o.retryCount < 5 ORDER BY o.createdAt ASC")
    List<OutboxEntity> findRetryableEvents(Pageable pageable);

    /**
     * Count unpublished events (for monitoring).
     */
    @Query("SELECT COUNT(o) FROM OutboxEntity o WHERE o.publishedAt IS NULL")
    long countUnpublished();

    /**
     * Find events by org ID (for debugging/auditing).
     */
    List<OutboxEntity> findByOrgIdOrderByCreatedAtDesc(UUID orgId);

    /**
     * Find events by aggregate (for debugging/auditing).
     */
    List<OutboxEntity> findByAggregateTypeAndAggregateIdOrderByCreatedAtDesc(String aggregateType, UUID aggregateId);

    /**
     * Published events in a time window, used to rebuild state after a consumer fix.
     */
    List<OutboxEntity> findByPublishedAtIsNotNullAndCreatedAtBetweenOrderByCreatedAtAsc(
            LocalDateTime from, LocalDateTime to);

    /**
     * Published events for one tenant in a time window.
     */
    List<OutboxEntity> findByPublishedAtIsNotNullAndOrgIdAndCreatedAtBetweenOrderByCreatedAtAsc(
            UUID orgId, LocalDateTime from, LocalDateTime to);
}
