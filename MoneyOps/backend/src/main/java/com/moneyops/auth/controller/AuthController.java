// src/main/java/com/moneyops/auth/controller/AuthController.java
package com.moneyops.auth.controller;

import com.moneyops.auth.dto.LoginRequest;
import com.moneyops.auth.dto.RegisterRequest;
import com.moneyops.auth.dto.TokenResponse;
import com.moneyops.auth.seed.DemoDataSeeder;
import com.moneyops.auth.service.AuthService;
import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.shared.dto.ApiResponse;
import com.moneyops.shared.exceptions.UnauthorizedException;
import com.moneyops.shared.utils.OrgContext;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/auth")
public class AuthController {

    @Autowired
    private AuthService authService;

    @Autowired
    private DemoDataSeeder demoDataSeeder;

    @PostMapping("/login")
    public ResponseEntity<ApiResponse<TokenResponse>> login(@RequestBody LoginRequest request) {
        TokenResponse token = authService.login(request);
        return ResponseEntity.ok(ApiResponse.success(token));
    }

    @PostMapping("/demo-login")
    public ResponseEntity<ApiResponse<TokenResponse>> demoLogin() {
        UserEntity demoUser = demoDataSeeder.ensureDemoAccountSeeded();
        TokenResponse token = authService.tokenForUser(demoUser.getId());
        return ResponseEntity.ok(ApiResponse.success(token));
    }

    @PostMapping("/register")
    public ResponseEntity<ApiResponse<TokenResponse>> register(@RequestBody RegisterRequest request) {
        TokenResponse token = authService.register(request);
        return ResponseEntity.ok(ApiResponse.success(token));
    }

    /**
     * Re-issue the caller's token from the authoritative DB user record.
     *
     * Onboarding attaches an org after the signup token was minted, so the
     * original token has no orgId claim. Services that validate claims only
     * (notably the AI gateway) need the refreshed token before the dashboard
     * makes its first AI request.
     */
    @PostMapping("/refresh")
    public ResponseEntity<ApiResponse<TokenResponse>> refresh() {
        String userId = OrgContext.getUserId();
        if (userId == null || userId.isBlank()) {
            throw new UnauthorizedException("Authenticated user could not be resolved");
        }
        TokenResponse token = authService.tokenForUser(userId);
        return ResponseEntity.ok(ApiResponse.success(token));
    }
}