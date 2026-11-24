package com.moneyops.monitoring;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.actuate.health.Health;
import org.springframework.boot.actuate.health.HealthIndicator;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

/**
 * Health indicator for database connections (PostgreSQL and MongoDB)
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class DatabaseHealthIndicator implements HealthIndicator {

    private final JdbcTemplate jdbcTemplate;
    private final MongoTemplate mongoTemplate;

    @Override
    public Health health() {
        try {
            // Check PostgreSQL
            jdbcTemplate.queryForObject("SELECT 1", Integer.class);
            
            // Check MongoDB
            mongoTemplate.getDb().listCollectionNames().first();
            
            return Health.up()
                    .withDetail("postgresql", "connected")
                    .withDetail("mongodb", "connected")
                    .build();
        } catch (Exception e) {
            log.error("Database health check failed", e);
            return Health.down()
                    .withDetail("error", e.getMessage())
                    .build();
        }
    }
}
