package com.moneyops.auth.security;

import org.junit.jupiter.api.Test;
import org.springframework.test.util.ReflectionTestUtils;

import java.nio.charset.StandardCharsets;
import java.util.Base64;

import static org.junit.jupiter.api.Assertions.assertTrue;

class JwtProviderTest {

    @Test
    void signsWithHs256EvenWhenSecretIsLongEnoughForHs512() {
        JwtProvider provider = new JwtProvider();
        ReflectionTestUtils.setField(provider, "jwtSecret", "s".repeat(64));
        ReflectionTestUtils.setField(provider, "jwtExpirationInMs", 3_600_000L);

        String token = provider.generateToken("user-1", "org-1");
        String header = new String(
                Base64.getUrlDecoder().decode(token.split("\\.")[0]),
                StandardCharsets.UTF_8
        );

        assertTrue(header.contains("\"alg\":\"HS256\""), header);
        assertTrue(provider.validateToken(token));
    }
}
