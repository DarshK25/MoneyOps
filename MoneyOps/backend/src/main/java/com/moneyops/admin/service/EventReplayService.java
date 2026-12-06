package com.moneyops.admin.service;

import com.moneyops.admin.dto.EventReplayResult;
import com.moneyops.events.outbox.OutboxEntity;
import com.moneyops.events.outbox.OutboxRepository;
import com.moneyops.shared.exceptions.BusinessRuleException;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;

/**
 * Rebuilds derived state by re-emitting previously published outbox events.
 *
 * <p>Replay writes new outbox rows rather than reusing the original event IDs:
 * consumers deduplicate on eventId, so reusing an ID would make a replay a
 * no-op. The normal outbox publisher then delivers the copies with the usual
 * retry/DLT guarantees.</p>
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class EventReplayService {

    private static final int MAX_EVENTS = 1000;
    private static final Duration MAX_WINDOW = Duration.ofDays(7);

    private final OutboxRepository outboxRepository;

    @Transactional
    public EventReplayResult replay(
            UUID orgId,
            LocalDateTime from,
            LocalDateTime to,
            boolean dryRun
    ) {
        if (orgId == null) {
            throw new BusinessRuleException("Organization context is required for replay");
        }
        if (from == null || to == null) {
            throw new BusinessRuleException("Replay requires both 'from' and 'to' timestamps");
        }
        if (from.isAfter(to)) {
            throw new BusinessRuleException("Replay 'from' must be before 'to'");
        }
        if (Duration.between(from, to).compareTo(MAX_WINDOW) > 0) {
            throw new BusinessRuleException("Replay window cannot exceed 7 days");
        }

        List<OutboxEntity> events = outboxRepository
                .findByPublishedAtIsNotNullAndOrgIdAndCreatedAtBetweenOrderByCreatedAtAsc(
                        orgId, from, to);

        if (events.size() > MAX_EVENTS) {
            throw new BusinessRuleException(
                    "Replay matched " + events.size() + " events; narrow the window to at most "
                            + MAX_EVENTS);
        }
        if (dryRun || events.isEmpty()) {
            return new EventReplayResult(
                    events.size(), 0, dryRun,
                    events.isEmpty() ? "No published events matched" : "Dry run only");
        }

        LocalDateTime now = LocalDateTime.now();
        List<OutboxEntity> copies = new ArrayList<>(events.size());
        for (OutboxEntity event : events) {
            copies.add(OutboxEntity.builder()
                    .aggregateType(event.getAggregateType())
                    .aggregateId(event.getAggregateId())
                    .eventType(event.getEventType())
                    .payload(event.getPayload())
                    .orgId(event.getOrgId())
                    .createdAt(now)
                    .retryCount(0)
                    .build());
        }
        outboxRepository.saveAll(copies);

        log.warn("event_replay_queued orgId={} matched={} window=({}, {})",
                orgId, copies.size(), from, to);
        return new EventReplayResult(
                events.size(), copies.size(), false,
                "Replay queued; outbox publisher will deliver it");
    }
}
