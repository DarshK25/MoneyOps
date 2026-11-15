package com.moneyops.onboarding.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.moneyops.jpa.entity.OrganizationEntity;
import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.jpa.repository.OrganizationJpaRepository;
import com.moneyops.jpa.repository.UserJpaRepository;
import com.moneyops.onboarding.dto.OnboardingRequest;
import com.moneyops.onboarding.dto.OnboardingStatusResponse;
import com.moneyops.users.repository.InviteRepository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.Spy;
import org.mockito.junit.jupiter.MockitoExtension;
import org.springframework.security.crypto.password.PasswordEncoder;

import java.util.List;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertNull;
import static org.junit.jupiter.api.Assertions.assertTrue;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class OnboardingServiceTest {

    @Mock
    private UserJpaRepository userJpaRepository;

    @Mock
    private OrganizationJpaRepository orgJpaRepository;

    @Mock
    private InviteRepository inviteRepository;

    @Mock
    private PasswordEncoder passwordEncoder;

    @Spy
    private ObjectMapper objectMapper = new ObjectMapper();

    @InjectMocks
    private OnboardingService onboardingService;

    @Test
    void getStatusReturnsNewUserWhenIdentityDoesNotExist() {
        when(userJpaRepository.findById("user-new")).thenReturn(Optional.empty());

        OnboardingStatusResponse response = onboardingService.getStatus("user-new");

        assertFalse(response.isOnboardingComplete());
        assertNull(response.getUserId());
        assertNull(response.getOrgId());
    }

    @Test
    void getStatusReturnsCompleteWhenUserHasOrg() {
        UserEntity user = new UserEntity();
        user.setId("user-1");
        user.setOrgId("org-1");

        when(userJpaRepository.findById("user-1")).thenReturn(Optional.of(user));

        OnboardingStatusResponse response = onboardingService.getStatus("user-1");

        assertTrue(response.isOnboardingComplete());
        assertEquals("user-1", response.getUserId());
        assertEquals("org-1", response.getOrgId());
    }

    @Test
    void getStatusReturnsIncompleteWhenUserHasNoOrg() {
        UserEntity user = new UserEntity();
        user.setId("user-2");
        user.setOrgId(null);
        user.setOnboardingComplete(false);

        when(userJpaRepository.findById("user-2")).thenReturn(Optional.of(user));

        OnboardingStatusResponse response = onboardingService.getStatus("user-2");

        assertFalse(response.isOnboardingComplete());
        assertNull(response.getOrgId());
    }

    @Test
    void repairOrganizationLinksUserToFirstCreatedOrg() {
        UserEntity user = new UserEntity();
        user.setId("user-3");
        user.setOrgId(null);

        OrganizationEntity org = new OrganizationEntity();
        org.setId("org-3");

        when(userJpaRepository.findById("user-3")).thenReturn(Optional.of(user));
        when(orgJpaRepository.findByCreatedByAndDeletedAtIsNull("user-3")).thenReturn(List.of(org));
        when(userJpaRepository.save(any(UserEntity.class))).thenAnswer(inv -> inv.getArgument(0));

        onboardingService.repairOrganizationLink("user-3");

        assertEquals("org-3", user.getOrgId());
        assertTrue(user.getOnboardingComplete());
        verify(userJpaRepository).save(user);
    }

    @Test
    void repairOrganizationDoesNothingWhenUserAlreadyHasOrg() {
        UserEntity user = new UserEntity();
        user.setId("user-4");
        user.setOrgId("org-4");

        when(userJpaRepository.findById("user-4")).thenReturn(Optional.of(user));

        onboardingService.repairOrganizationLink("user-4");

        verify(orgJpaRepository, never()).findByCreatedByAndDeletedAtIsNull(any());
        verify(userJpaRepository, never()).save(any(UserEntity.class));
    }

    @Test
    void createBusinessCreatesOrgAndLinksUser() {
        OnboardingRequest request = new OnboardingRequest();
        request.setUserId("user-5");
        request.setLegalName("Acme LLC");

        UserEntity user = new UserEntity();
        user.setId("user-5");

        when(userJpaRepository.findById("user-5")).thenReturn(Optional.of(user));
        when(userJpaRepository.save(any(UserEntity.class))).thenAnswer(inv -> inv.getArgument(0));
        when(orgJpaRepository.save(any(OrganizationEntity.class))).thenAnswer(inv -> inv.getArgument(0));

        OnboardingStatusResponse response = onboardingService.createBusiness(request);

        assertTrue(response.isOnboardingComplete());
        assertEquals("user-5", response.getUserId());
        assertEquals(user.getOrgId(), response.getOrgId());
        assertEquals("OWNER", user.getRole());
        assertTrue(user.getOnboardingComplete());
        verify(orgJpaRepository).save(any(OrganizationEntity.class));
    }

    @Test
    void createBusinessReusesExistingUserByEmail() {
        OnboardingRequest request = new OnboardingRequest();
        request.setUserId("user-6");
        request.setEmail("owner@example.com");
        request.setLegalName("Reuse LLC");

        UserEntity existing = new UserEntity();
        existing.setId("user-6");
        existing.setEmail("owner@example.com");
        existing.setOrgId("org-6");
        existing.setOnboardingComplete(true);

        when(userJpaRepository.findByEmailAndDeletedAtIsNull("owner@example.com"))
                .thenReturn(Optional.of(existing));
        when(userJpaRepository.save(any(UserEntity.class))).thenAnswer(inv -> inv.getArgument(0));
        when(orgJpaRepository.save(any(OrganizationEntity.class))).thenAnswer(inv -> inv.getArgument(0));

        OnboardingStatusResponse response = onboardingService.createBusiness(request);

        assertTrue(response.isOnboardingComplete());
        assertEquals("user-6", response.getUserId());
        verify(userJpaRepository, never()).findById(any());
        verify(orgJpaRepository).save(any(OrganizationEntity.class));
    }
}
