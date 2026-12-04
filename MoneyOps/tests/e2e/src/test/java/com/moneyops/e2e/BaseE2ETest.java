package com.moneyops.e2e;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.redis.testcontainers.RedisContainer;
import io.restassured.RestAssured;
import io.restassured.specification.RequestSpecification;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.kafka.core.KafkaTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.containers.KafkaContainer;
import org.testcontainers.containers.MongoDBContainer;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.junit.jupiter.Container;
import org.testcontainers.junit.jupiter.Testcontainers;
import org.testcontainers.utility.DockerImageName;

import java.time.Duration;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.TimeUnit;

/**
 * Base class for E2E tests with TestContainers infrastructure
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Testcontainers
public abstract class BaseE2ETest {

    @LocalServerPort
    protected int port;

    @Container
    protected static PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>(
            DockerImageName.parse("postgres:15-alpine"))
            .withDatabaseName("moneyops_test")
            .withUsername("test")
            .withPassword("test")
            .withStartupTimeout(Duration.ofMinutes(2));

    @Container
    protected static MongoDBContainer mongodb = new MongoDBContainer(
            DockerImageName.parse("mongo:7.0"))
            .withStartupTimeout(Duration.ofMinutes(2));

    @Container
    protected static KafkaContainer kafka = new KafkaContainer(
            DockerImageName.parse("confluentinc/cp-kafka:7.5.0"))
            .withStartupTimeout(Duration.ofMinutes(2));

    @Container
    protected static RedisContainer redis = new RedisContainer(
            DockerImageName.parse("redis:7-alpine"))
            .withStartupTimeout(Duration.ofMinutes(2));

    @Autowired
    protected MongoTemplate mongoTemplate;

    @Autowired(required = false)
    protected KafkaTemplate<String, String> kafkaTemplate;

    protected ObjectMapper objectMapper = new ObjectMapper();

    // Test metrics
    protected static Map<String, TestMetrics> testMetrics = new ConcurrentHashMap<>();
    protected static List<ScenarioResult> scenarioResults = new ArrayList<>();

    @DynamicPropertySource
    static void configureProperties(DynamicPropertyRegistry registry) {
        // PostgreSQL
        registry.add("spring.datasource.url", postgres::getJdbcUrl);
        registry.add("spring.datasource.username", postgres::getUsername);
        registry.add("spring.datasource.password", postgres::getPassword);
        
        // MongoDB
        registry.add("spring.data.mongodb.uri", mongodb::getReplicaSetUrl);
        
        // Kafka
        registry.add("spring.kafka.bootstrap-servers", kafka::getBootstrapServers);
        
        // Redis
        registry.add("spring.data.redis.host", redis::getHost);
        registry.add("spring.data.redis.port", redis::getFirstMappedPort);
    }

    @BeforeAll
    public static void setupContainers() {
        // Ensure all containers are started
        postgres.start();
        mongodb.start();
        kafka.start();
        redis.start();
    }

    @BeforeEach
    public void setupRestAssured() {
        RestAssured.port = port;
        RestAssured.baseURI = "http://localhost";
    }

    protected RequestSpecification givenAuth(String orgId, String userId) {
        return RestAssured.given()
                .header("X-Organization-Id", orgId)
                .header("X-User-Id", userId)
                .contentType("application/json");
    }

    protected void recordMetrics(String testName, long latencyMs, boolean success) {
        TestMetrics metrics = testMetrics.computeIfAbsent(testName, k -> new TestMetrics());
        metrics.addLatency(latencyMs);
        if (success) {
            metrics.incrementSuccess();
        } else {
            metrics.incrementFailure();
        }
    }

    protected void recordScenarioResult(String scenarioName, boolean passed, long latencyMs, String details) {
        ScenarioResult result = new ScenarioResult();
        result.name = scenarioName;
        result.passed = passed;
        result.latency_ms = (int) latencyMs;
        result.details = details;
        scenarioResults.add(result);
    }

    // Helper method to wait for async operations
    protected void waitForAsync(Runnable assertion, Duration timeout) throws Exception {
        long deadline = System.currentTimeMillis() + timeout.toMillis();
        Exception lastException = null;
        
        while (System.currentTimeMillis() < deadline) {
            try {
                assertion.run();
                return;
            } catch (Exception e) {
                lastException = e;
                TimeUnit.MILLISECONDS.sleep(100);
            }
        }
        
        throw new AssertionError("Async operation timed out", lastException);
    }

    // Data classes
    public static class TestMetrics {
        private final List<Long> latencies = new ArrayList<>();
        private int successCount = 0;
        private int failureCount = 0;

        public synchronized void addLatency(long latency) {
            latencies.add(latency);
        }

        public synchronized void incrementSuccess() {
            successCount++;
        }

        public synchronized void incrementFailure() {
            failureCount++;
        }

        public synchronized double getAverageLatency() {
            return latencies.stream().mapToLong(Long::longValue).average().orElse(0.0);
        }

        public synchronized int getSuccessCount() {
            return successCount;
        }

        public synchronized int getFailureCount() {
            return failureCount;
        }

        public synchronized int getTotalCount() {
            return successCount + failureCount;
        }

        public synchronized double getSuccessRate() {
            int total = getTotalCount();
            return total > 0 ? (double) successCount / total * 100 : 0.0;
        }
    }

    public static class ScenarioResult {
        public String name;
        public boolean passed;
        public int latency_ms;
        public String details;
    }
}
