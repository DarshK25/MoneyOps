// src/main/java/com/moneyops/auth/config/SecurityConfig.java
package com.moneyops.auth.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.moneyops.auth.security.AuthEntryPoint;
import com.moneyops.auth.security.InMemoryAuthorizationRequestRepository;
import com.moneyops.auth.security.JwtFilter;
import com.moneyops.auth.security.OAuth2SuccessHandler;
import com.moneyops.auth.security.ServiceTokenFilter;
import com.moneyops.idempotency.IdempotencyFilter;
import com.moneyops.idempotency.service.IdempotencyService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.context.annotation.Lazy;
import org.springframework.security.config.annotation.method.configuration.EnableMethodSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.oauth2.client.web.AuthorizationRequestRepository;
import org.springframework.security.oauth2.core.endpoint.OAuth2AuthorizationRequest;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;

@Configuration
@EnableWebSecurity
@EnableMethodSecurity
public class SecurityConfig {

    private static final Logger log = LoggerFactory.getLogger(SecurityConfig.class);

    private final JwtFilter jwtFilter;
    private final AuthEntryPoint authEntryPoint;
    private final OAuth2SuccessHandler oAuth2SuccessHandler;
    private final ServiceTokenFilter serviceTokenFilter;
    private final IdempotencyService idempotencyService;
    private final ObjectMapper objectMapper;
    private final AuthorizationRequestRepository<OAuth2AuthorizationRequest> authorizationRequestRepository;

    public SecurityConfig(
            JwtFilter jwtFilter,
            AuthEntryPoint authEntryPoint,
            OAuth2SuccessHandler oAuth2SuccessHandler,
            ServiceTokenFilter serviceTokenFilter,
            IdempotencyService idempotencyService,
            ObjectMapper objectMapper,
            InMemoryAuthorizationRequestRepository authorizationRequestRepository
    ) {
        this.jwtFilter = jwtFilter;
        this.authEntryPoint = authEntryPoint;
        this.oAuth2SuccessHandler = oAuth2SuccessHandler;
        this.serviceTokenFilter = serviceTokenFilter;
        this.idempotencyService = idempotencyService;
        this.objectMapper = objectMapper;
        this.authorizationRequestRepository = authorizationRequestRepository;
    }



    @Bean
    public SecurityFilterChain filterChain(HttpSecurity http) throws Exception {
        http.csrf(csrf -> csrf.disable());

        http.exceptionHandling(ex -> 
            ex.authenticationEntryPoint(authEntryPoint)
        );

        http.sessionManagement(session -> 
            session.sessionCreationPolicy(SessionCreationPolicy.IF_REQUIRED)
        );

        http.authorizeHttpRequests(auth -> auth
            // Public endpoints — no auth required
            .requestMatchers(
                "/api/auth/login",
                "/api/auth/register",
                "/api/auth/demo-login",
                "/oauth2/**",
                "/swagger-ui/**",
                "/v3/api-docs/**",
                "/actuator/health",
                "/actuator/health/**",
                "/actuator/ready"
            ).permitAll()
            // Onboarding needs token (JWT from register/login)
            .requestMatchers("/api/onboarding/**").authenticated()
            // All other API routes require authentication
            .requestMatchers("/api/**").authenticated()
            .anyRequest().authenticated()
        );

        http.oauth2Login(oauth -> 
            oauth.authorizationEndpoint(auth -> 
                    auth.authorizationRequestRepository(authorizationRequestRepository))
                .successHandler(oAuth2SuccessHandler)
                .failureHandler((request, response, exception) -> {
                    log.error("OAuth2 login failed", exception);
                    String frontendUrl = System.getenv().getOrDefault("FRONTEND_URL", "http://localhost:3000");
                    response.sendRedirect(frontendUrl + "/auth/sign-in?oauth_error=1");
                })
        );

        // ServiceTokenFilter runs FIRST so internal AI-Gateway calls
        // are authenticated before the JWT filter sees the request.
        http.addFilterBefore(serviceTokenFilter, UsernamePasswordAuthenticationFilter.class);
        http.addFilterBefore(jwtFilter, UsernamePasswordAuthenticationFilter.class);
        // Runs after JwtFilter so OrgContext (org/user) is populated when scoping keys.
        http.addFilterAfter(new IdempotencyFilter(idempotencyService, objectMapper), JwtFilter.class);

        return http.build();
    }
}
