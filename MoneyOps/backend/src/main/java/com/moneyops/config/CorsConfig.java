// src/main/java/com/moneyops/config/CorsConfig.java
package com.moneyops.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.web.servlet.config.annotation.CorsRegistry;
import org.springframework.web.servlet.config.annotation.WebMvcConfigurer;

import java.util.Arrays;

@Configuration
public class CorsConfig {

    private static final String DEFAULT_ORIGINS =
            "http://localhost:3000,http://localhost:8000,http://localhost:8001,http://localhost:8002";

    @Value("${CORS_ALLOWED_ORIGINS:" + DEFAULT_ORIGINS + "}")
    private String allowedOrigins;

    @Value("${ENVIRONMENT:development}")
    private String environment;

    @Bean
    public WebMvcConfigurer corsConfigurer() {
        String[] origins = filterForEnvironment(parseOrigins(allowedOrigins), environment);
        return new WebMvcConfigurer() {
            @Override
            public void addCorsMappings(CorsRegistry registry) {
                registry.addMapping("/**")
                        .allowedOrigins(origins)
                        .allowedMethods("GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH")
                        .allowedHeaders("*")
                        .allowCredentials(true);
            }
        };
    }

    static String[] parseOrigins(String raw) {
        String[] origins = Arrays.stream(raw.split(","))
                .map(String::trim)
                .filter(origin -> !origin.isEmpty())
                .toArray(String[]::new);
        if (Arrays.asList(origins).contains("*")) {
            throw new IllegalStateException(
                    "CORS_ALLOWED_ORIGINS cannot contain '*' when credentials are enabled");
        }
        return origins;
    }

    static String[] filterForEnvironment(String[] origins, String environment) {
        if ("production".equalsIgnoreCase(environment) || "prod".equalsIgnoreCase(environment)) {
            return Arrays.stream(origins)
                    .filter(origin -> !origin.contains("localhost") && !origin.contains("127.0.0.1"))
                    .toArray(String[]::new);
        }
        return origins;
    }
}
