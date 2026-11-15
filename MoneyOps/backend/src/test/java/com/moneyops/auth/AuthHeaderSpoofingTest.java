package com.moneyops.auth;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.moneyops.auth.security.JwtProvider;
import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.jpa.repository.UserJpaRepository;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.ActiveProfiles;
import org.springframework.test.web.servlet.MockMvc;

import java.time.LocalDateTime;
import java.util.UUID;

import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;

/**
 * Regression tests for the removed header-based auth bypass and the new
 * header-vs-token validation in JwtFilter / ServiceTokenFilter.
 *
 * Security invariants:
 *  1. No valid JWT + X-User-Id header → 401 (the old fallback authenticated
 *     anyone who sent this header — a full auth bypass).
 *  2. Valid JWT + X-Org-Id header belonging to ANOTHER org → 403
 *     (cross-tenant data access).
 *  3. Valid JWT + X-User-Id header of ANOTHER user → 403 (attribution spoofing).
 *  4. Valid JWT + org header on a user with no org yet → ignored, request passes.
 *  5. Valid JWT + org header matching the token's orgId claim (DB org absent)
 *     → passes.
 */
@SpringBootTest
@AutoConfigureMockMvc
@ActiveProfiles("test")
class AuthHeaderSpoofingTest {

    @Autowired
    private MockMvc mockMvc;

    @Autowired
    private JwtProvider jwtProvider;

    @Autowired
    private UserJpaRepository userJpaRepository;

    private String userId;
    private String orgId;
    private String otherOrgId;
    private String otherUserId;
    private String orglessUserId;

    @BeforeEach
    void setUp() {
        userJpaRepository.deleteAll();

        orgId = UUID.randomUUID().toString();
        otherOrgId = UUID.randomUUID().toString();
        userId = UUID.randomUUID().toString();
        otherUserId = UUID.randomUUID().toString();
        orglessUserId = UUID.randomUUID().toString();

        UserEntity existing = new UserEntity();
        existing.setId(userId);
        existing.setEmail("owner@voltnest.io");
        existing.setName("Owner");
        existing.setRole("OWNER");
        existing.setStatus("ACTIVE");
        existing.setOrgId(orgId);
        existing.setOnboardingComplete(true);
        existing.setCreatedBy("oauth");
        existing.setUpdatedBy("oauth");
        existing.setCreatedAt(LocalDateTime.now().minusDays(10));
        userJpaRepository.save(existing);

        UserEntity orgless = new UserEntity();
        orgless.setId(orglessUserId);
        orgless.setEmail("newbie@voltnest.io");
        orgless.setName("New User");
        orgless.setRole("STAFF");
        orgless.setStatus("ACTIVE");
        orgless.setOrgId(null);
        orgless.setOnboardingComplete(false);
        orgless.setCreatedBy("oauth");
        orgless.setUpdatedBy("oauth");
        orgless.setCreatedAt(LocalDateTime.now());
        userJpaRepository.save(orgless);
    }

    // ─── 1. The removed auth bypass ──────────────────────────────────────────

    @Test
    void noToken_withSpoofedUserIdHeader_returns401() throws Exception {
        mockMvc.perform(get("/api/users/me")
                        .header("X-User-Id", userId)
                        .header("X-Org-Id", orgId))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void noToken_withOrgHeaderOnly_returns401() throws Exception {
        mockMvc.perform(get("/api/users/me")
                        .header("X-Org-Id", orgId))
                .andExpect(status().isUnauthorized());
    }

    @Test
    void garbageToken_withSpoofedUserIdHeader_returns401() throws Exception {
        mockMvc.perform(get("/api/users/me")
                        .header("Authorization", "Bearer garbage.token.here")
                        .header("X-User-Id", userId))
                .andExpect(status().isUnauthorized());
    }

    // ─── 2/3. Header spoofing with a valid JWT ───────────────────────────────

    @Test
    void validJwt_spoofedOrgHeader_returns403() throws Exception {
        String token = jwtProvider.generateToken(userId, orgId);

        mockMvc.perform(get("/api/users/me")
                        .header("Authorization", "Bearer " + token)
                        .header("X-Org-Id", otherOrgId))
                .andExpect(status().isForbidden());
    }

    @Test
    void validJwt_spoofedUserIdHeader_returns403() throws Exception {
        String token = jwtProvider.generateToken(userId, orgId);

        mockMvc.perform(get("/api/users/me")
                        .header("Authorization", "Bearer " + token)
                        .header("X-User-Id", otherUserId)
                        .header("X-Org-Id", orgId))
                .andExpect(status().isForbidden());
    }

    // ─── 4/5. Legitimate header usage still works ────────────────────────────

    @Test
    void validJwt_matchingHeaders_ok() throws Exception {
        String token = jwtProvider.generateToken(userId, orgId);

        mockMvc.perform(get("/api/users/me")
                        .header("Authorization", "Bearer " + token)
                        .header("X-User-Id", userId)
                        .header("X-Org-Id", orgId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(userId))
                .andExpect(jsonPath("$.orgId").value(orgId));
    }

    @Test
    void validJwt_orglessUserWithOrgHeader_isIgnoredNotTrusted() throws Exception {
        // User has no org yet; an X-Org-Id header must be ignored, not used to
        // grant an org context
        String token = jwtProvider.generateToken(orglessUserId, null);

        mockMvc.perform(get("/api/users/me")
                        .header("Authorization", "Bearer " + token)
                        .header("X-User-Id", orglessUserId)
                        .header("X-Org-Id", otherOrgId))
                .andExpect(status().isOk())
                .andExpect(jsonPath("$.id").value(orglessUserId))
                .andExpect(jsonPath("$.orgId").doesNotExist());
    }

    @Test
    void validJwt_headerMatchesTokenOrgClaim_ok() throws Exception {
        // DB user has no org, but the token carries an orgId claim — the claim
        // is the fallback authority and a matching header is accepted
        String token = jwtProvider.generateToken(orglessUserId, otherOrgId);

        mockMvc.perform(get("/api/users/me")
                        .header("Authorization", "Bearer " + token)
                        .header("X-User-Id", orglessUserId)
                        .header("X-Org-Id", otherOrgId))
                .andExpect(status().isOk());
    }

    @Test
    void validJwt_headerContradictsTokenOrgClaim_returns403() throws Exception {
        // Token org claim says otherOrgId, header claims yet another org
        String token = jwtProvider.generateToken(orglessUserId, otherOrgId);
        String thirdOrgId = UUID.randomUUID().toString();

        mockMvc.perform(get("/api/users/me")
                        .header("Authorization", "Bearer " + token)
                        .header("X-User-Id", orglessUserId)
                        .header("X-Org-Id", thirdOrgId))
                .andExpect(status().isForbidden());
    }
}
