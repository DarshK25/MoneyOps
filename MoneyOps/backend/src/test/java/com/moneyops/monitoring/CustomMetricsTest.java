package com.moneyops.monitoring;

import com.moneyops.queue.RedisQueueConfig;
import com.moneyops.queue.RedisQueueService;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.when;

class CustomMetricsTest {

    @Test
    void exposesRedisQueueDepthAndDeadLetterGauges() {
        SimpleMeterRegistry registry = new SimpleMeterRegistry();
        RedisQueueService queueService = mock(RedisQueueService.class);
        when(queueService.getQueueSize(RedisQueueConfig.QUEUE_EMAIL)).thenReturn(7L);
        when(queueService.getQueueSize(RedisQueueConfig.QUEUE_EMAIL + ":dlq")).thenReturn(2L);

        new CustomMetrics(registry, queueService);

        assertThat(registry.get("redis_queue_size").tag("queue", "email").gauge().value())
                .isEqualTo(7.0);
        assertThat(registry.get("redis_queue_size").tag("queue", "email_dlq").gauge().value())
                .isEqualTo(2.0);
    }

    @Test
    void queueGaugeReturnsMinusOneWhenRedisFails() {
        SimpleMeterRegistry registry = new SimpleMeterRegistry();
        RedisQueueService queueService = mock(RedisQueueService.class);
        when(queueService.getQueueSize(RedisQueueConfig.QUEUE_PDF))
                .thenThrow(new IllegalStateException("redis down"));

        new CustomMetrics(registry, queueService);

        assertThat(registry.get("redis_queue_size").tag("queue", "pdf").gauge().value())
                .isEqualTo(-1.0);
    }
}
