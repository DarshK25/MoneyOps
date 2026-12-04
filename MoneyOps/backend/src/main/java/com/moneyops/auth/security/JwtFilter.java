// src/main/java/com/moneyops/auth/security/JwtFilter.java
package com.moneyops.auth.security;

import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.jpa.repository.UserJpaRepository;
import com.moneyops.shared.constants.AppConstants;
import com.moneyops.shared.utils.OrgContext;
import com.moneyops.shared.utils.RequestContext;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.core.userdetails.UserDetails;
import org.springframework.security.core.userdetails.UserDetailsService;
import org.springframework.security.web.authentication.WebAuthenticationDetailsSource;
import org.springframework.stereotype.Component;
import org.springframework.util.StringUtils;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.Optional;

@Component
@Slf4j
public class JwtFilter extends OncePerRequestFilter {

    @Autowired
    private JwtProvider jwtProvider;

    @Autowired
    private UserJpaRepository userJpaRepository;

    @Autowired
    private UserDetailsService userDetailsService;

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain filterChain)
            throws ServletException, IOException {

        String token = getJwtFromRequest(request);
        var existingAuth = SecurityContextHolder.getContext().getAuthentication();

        if (token == null && existingAuth != null && existingAuth.isAuthenticated()) {
            try {
                populateOrgContextFromPrincipal(existingAuth);
                filterChain.doFilter(request, response);
            } finally {
                OrgContext.clear();
                RequestContext.clear();
            }
            return;
        }

        if (token != null && jwtProvider.validateToken(token)) {
            final String userId = jwtProvider.getUserIdFromToken(token);
            UserDetails userDetails = userDetailsService.loadUserByUsername(userId);

            UsernamePasswordAuthenticationToken authentication =
                    new UsernamePasswordAuthenticationToken(userDetails, null, userDetails.getAuthorities());
            authentication.setDetails(new WebAuthenticationDetailsSource().buildDetails(request));

            SecurityContextHolder.getContext().setAuthentication(authentication);

            // Populate request metadata for audit logging
            RequestContext.setIpAddress(RequestContext.resolveIp(request));
            RequestContext.setUserAgent(request.getHeader("User-Agent"));

            try {
                Optional<UserEntity> userOpt = userJpaRepository.findById(userId);

                // Reject requests whose X-User-Id / X-Org-Id headers contradict the
                // authenticated identity — headers are client-supplied and spoofable.
                if (!validateHeadersAgainstToken(request, token, userId, userOpt)) {
                    log.warn("Rejected request: identity headers contradict authenticated JWT (user={})", userId);
                    response.sendError(HttpServletResponse.SC_FORBIDDEN,
                            "Identity headers do not match the authenticated user");
                    return;
                }

                userOpt.ifPresentOrElse(user -> {
                    if (user.getDeletedAt() != null) {
                        log.warn("Authenticated user {} is soft-deleted", user.getId());
                        return;
                    }
                    OrgContext.setUserId(user.getId());
                    if (user.getOrgId() != null) {
                        OrgContext.setOrgId(user.getOrgId());
                    }
                }, () -> {
                    OrgContext.setUserId(userId);
                });

                log.debug("Final context - User: {}, Org: {}", OrgContext.getUserId(), OrgContext.getOrgId());
                filterChain.doFilter(request, response);
            } finally {
                OrgContext.clear();
                RequestContext.clear();
            }
        } else {
            try {
                populateOrgContextFromPrincipal(existingAuth);
                filterChain.doFilter(request, response);
            } finally {
                OrgContext.clear();
                RequestContext.clear();
            }
        }
    }

    private void populateOrgContextFromPrincipal(org.springframework.security.core.Authentication authentication) {
        if (authentication == null || authentication.getName() == null) {
            return;
        }
        String principal = authentication.getName();
        if ("ai-gateway-service".equals(principal)) {
            return;
        }
        if (OrgContext.getUserId() != null) {
            return;
        }
        userJpaRepository.findById(principal).ifPresent(user -> {
            if (user.getDeletedAt() != null) {
                return;
            }
            OrgContext.setUserId(user.getId());
            if (user.getOrgId() != null) {
                OrgContext.setOrgId(user.getOrgId());
            }
        });
    }

    /**
     * Validates client-supplied X-User-Id / X-Org-Id headers against the
     * authenticated JWT identity. The DB user record is the authoritative
     * source for the org; the token's orgId claim is the fallback when the
     * user record has no org yet (fresh signup, mid-onboarding).
     *
     * A missing header is fine. A contradicting header is a spoofing attempt.
     * An org header on a user with no org yet is ignored, not trusted.
     */
    private boolean validateHeadersAgainstToken(HttpServletRequest request, String token,
                                                String tokenUserId, Optional<UserEntity> userOpt) {
        String userIdHeader = request.getHeader(AppConstants.HEADER_USER_ID);
        if (StringUtils.hasText(userIdHeader) && !userIdHeader.equals(tokenUserId)) {
            return false;
        }

        String orgIdHeader = request.getHeader(AppConstants.HEADER_ORG_ID);
        if (!StringUtils.hasText(orgIdHeader)) {
            return true;
        }

        String authoritativeOrgId = userOpt.map(UserEntity::getOrgId).orElse(null);
        if (authoritativeOrgId == null || authoritativeOrgId.isBlank()) {
            authoritativeOrgId = jwtProvider.getOrgIdFromToken(token);
        }
        if (authoritativeOrgId == null || authoritativeOrgId.isBlank()) {
            // Identity has no org yet — ignore the header rather than trust it
            return true;
        }
        return orgIdHeader.equals(authoritativeOrgId);
    }

    private String getJwtFromRequest(HttpServletRequest request) {
        String bearerToken = request.getHeader("Authorization");
        if (bearerToken != null && bearerToken.startsWith("Bearer ")) {
            return bearerToken.substring(7);
        }
        return null;
    }
}
