package com.moneyops.monitoring;

import com.moneyops.queue.RedisQueueConfig;
import com.moneyops.queue.RedisQueueService;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.Gauge;
import io.micrometer.core.instrument.MeterRegistry;
import io.micrometer.core.instrument.Timer;
import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import java.util.concurrent.atomic.AtomicInteger;
import java.util.concurrent.atomic.AtomicLong;

/**
 * Custom Prometheus metrics for MoneyOps backend
 * Tracks outbox lag, cache hit rates, and AI agent execution time
 */
@Component
@Slf4j
public class CustomMetrics {

    private final MeterRegistry registry;
    private final RedisQueueService redisQueueService;
    
    // Outbox metrics
    private final AtomicInteger outboxUnpublishedCount = new AtomicInteger(0);
    private final AtomicLong outboxPublishingLagSeconds = new AtomicLong(0);
    private final Counter outboxEventsPublished;
    private final Counter outboxEventsFailed;
    private final Counter outboxRetryAttempts;
    
    // Cache metrics
    private final Counter redisCacheHits;
    private final Counter redisCacheMisses;
    private final AtomicInteger semanticCacheHitRate = new AtomicInteger(0);
    
    // Business metrics
    private final Counter invoicesCreated;
    private final Counter paymentsRecorded;
    private final Counter agentExecutions;
    private final Timer agentExecutionTime;

    public CustomMetrics(MeterRegistry registry, RedisQueueService redisQueueService) {
        this.registry = registry;
        this.redisQueueService = redisQueueService;
        
        // Register outbox metrics
        Gauge.builder("outbox_unpublished_count", outboxUnpublishedCount, AtomicInteger::get)
                .description("Number of unpublished events in outbox")
                .register(registry);
        
        Gauge.builder("outbox_publishing_lag_seconds", outboxPublishingLagSeconds, AtomicLong::get)
                .description("Time since oldest unpublished event (seconds)")
                .register(registry);
        
        outboxEventsPublished = Counter.builder("outbox_events_published_total")
                .description("Total outbox events published successfully")
                .register(registry);
        
        outboxEventsFailed = Counter.builder("outbox_events_failed_total")
                .description("Total outbox events that failed to publish")
                .register(registry);
        
        outboxRetryAttempts = Counter.builder("outbox_retry_attempts_total")
                .description("Total outbox publishing retry attempts")
                .register(registry);
        
        // Register cache metrics
        redisCacheHits = Counter.builder("redis_cache_hits_total")
                .description("Total cache hits")
                .tag("cache_type", "redis")
                .tag("service", "backend")
                .register(registry);
        
        redisCacheMisses = Counter.builder("redis_cache_misses_total")
                .description("Total cache misses")
                .tag("cache_type", "redis")
                .tag("service", "backend")
                .register(registry);
        
        Gauge.builder("semantic_cache_hit_rate", semanticCacheHitRate, AtomicInteger::get)
                .description("Semantic cache hit rate (0-100)")
                .register(registry);
        
        // Register Redis queue metrics
        registerQueueGauge("email", RedisQueueConfig.QUEUE_EMAIL);
        registerQueueGauge("pdf", RedisQueueConfig.QUEUE_PDF);
        registerQueueGauge("treds", RedisQueueConfig.QUEUE_TREDS);
        registerQueueGauge("notification", RedisQueueConfig.QUEUE_NOTIFICATION);
        
        // Register business metrics
        invoicesCreated = Counter.builder("business_invoices_created_total")
                .description("Total invoices created")
                .register(registry);
        
        paymentsRecorded = Counter.builder("business_payments_recorded_total")
                .description("Total payments recorded")
                .register(registry);
        
        agentExecutions = Counter.builder("agent_execution_total")
                .description("Total AI agent executions")
                .tag("agent_type", "unknown")
                .tag("status", "success")
                .register(registry);
        
        agentExecutionTime = Timer.builder("agent_execution_duration_seconds")
                .description("AI agent execution time")
                .tag("agent_type", "unknown")
                .register(registry);
        
        log.info("Custom metrics registered successfully");
    }
    
    // Outbox metrics
    public void setOutboxUnpublishedCount(int count) {
        outboxUnpublishedCount.set(count);
    }
    
    public void setOutboxPublishingLag(long seconds) {
        outboxPublishingLagSeconds.set(seconds);
    }
    
    public void incrementOutboxEventsPublished() {
        outboxEventsPublished.increment();
    }
    
    public void incrementOutboxEventsFailed() {
        outboxEventsFailed.increment();
    }
    
    public void incrementOutboxRetryAttempts() {
        outboxRetryAttempts.increment();
    }
    
    // Cache metrics
    public void recordCacheHit() {
        redisCacheHits.increment();
    }
    
    public void recordCacheMiss() {
        redisCacheMisses.increment();
    }
    
    public void setSemanticCacheHitRate(int hitRatePercent) {
        semanticCacheHitRate.set(hitRatePercent);
    }
    
    // Business metrics
    public void recordInvoiceCreated() {
        invoicesCreated.increment();
    }
    
    public void recordPaymentRecorded() {
        paymentsRecorded.increment();
    }
    
    public void recordAgentExecution(String agentType, String status, long durationMs) {
        Counter.builder("agent_execution_total")
                .description("Total AI agent executions")
                .tag("agent_type", agentType)
                .tag("status", status)
                .register(registry)
                .increment();
        
        Timer.builder("agent_execution_duration_seconds")
                .description("AI agent execution time")
                .tag("agent_type", agentType)
                .register(registry)
                .record(java.time.Duration.ofMillis(durationMs));
    }
    
    private void registerQueueGauge(String label, String queueName) {
        Gauge.builder("redis_queue_size", () -> queueSize(queueName))
                .description("Number of jobs waiting in a Redis queue")
                .tag("queue", label)
                .register(registry);
        Gauge.builder("redis_queue_size", () -> queueSize(queueName + ":dlq"))
                .description("Number of jobs waiting in a Redis dead-letter queue")
                .tag("queue", label + "_dlq")
                .register(registry);
    }

    private double queueSize(String queueName) {
        try {
            Long size = redisQueueService.getQueueSize(queueName);
            return size != null ? size.doubleValue() : 0.0;
        } catch (Exception e) {
            log.debug("Failed to read Redis queue size for {}", queueName, e);
            return -1.0;
        }
    }

    public MeterRegistry getRegistry() {
        return registry;
    }
}
