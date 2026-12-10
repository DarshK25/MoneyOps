package com.moneyops.teams.service;

import com.moneyops.auth.dto.TokenResponse;
import com.moneyops.auth.service.AuthService;
import com.moneyops.invites.TeamInvite;
import com.moneyops.invites.TeamInviteRepository;
import com.moneyops.jpa.entity.OrganizationEntity;
import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.jpa.repository.OrganizationJpaRepository;
import com.moneyops.jpa.repository.UserJpaRepository;
import com.moneyops.organizations.dto.BusinessOrganizationDto;
import com.moneyops.organizations.mapper.OrganizationMapper;
import com.moneyops.organizations.repository.BusinessOrganizationRepository;
import com.moneyops.security.team.TeamSecurityCodeService;
import com.moneyops.shared.exceptions.ForbiddenException;
import com.moneyops.shared.exceptions.NotFoundException;
import com.moneyops.shared.exceptions.UnauthorizedException;
import com.moneyops.shared.exceptions.ValidationException;
import com.moneyops.shared.utils.OrgContext;
import com.moneyops.teams.dto.InviteDTO;
import com.moneyops.teams.dto.TeamMemberDTO;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneOffset;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.Locale;
import java.util.Set;

@Service
@RequiredArgsConstructor
public class TeamService {

    private static final Set<String> MANAGEABLE_ROLES = Set.of("ADMIN", "MANAGER", "STAFF", "VIEWER");

    private final UserJpaRepository userJpaRepository;
    private final OrganizationJpaRepository organizationJpaRepository;
    private final AuthService authService;
    private final BusinessOrganizationRepository businessOrganizationRepository;
    private final OrganizationMapper organizationMapper;
    private final InviteService inviteService;
    private final TeamInviteRepository teamInviteRepository;
    private final TeamSecurityCodeService teamSecurityCodeService;

    public List<TeamMemberDTO> getMembers(String fallbackOrgId) {
        UserEntity currentUser = resolveCurrentUser();
        String orgId = resolveOrgId(currentUser, fallbackOrgId);

        List<TeamMemberDTO> members = new ArrayList<>();

        userJpaRepository.findByOrgIdAndDeletedAtIsNull(orgId).stream()
                .map(this::toTeamMemberDto)
                .forEach(members::add);

        for (TeamInvite invite : teamInviteRepository.findAllByOrgIdOrderByCreatedAtDesc(orgId)) {
            if (!"PENDING".equalsIgnoreCase(invite.getStatus())) {
                continue;
            }

            if (invite.getExpiresAt() != null && invite.getExpiresAt().isBefore(Instant.now())) {
                invite.setStatus("EXPIRED");
                teamInviteRepository.save(invite);
                continue;
            }

            members.add(TeamMemberDTO.builder()
                    .id("invite:" + invite.getId())
                    .name("Pending invite")
                    .email(invite.getEmail())
                    .role(invite.getRole())
                    .status("PENDING")
                    .joinedAt(toLocalDateTime(invite.getCreatedAt()))
                    .pendingInvite(true)
                    .build());
        }

        members.sort(Comparator
                .comparing(TeamMemberDTO::isPendingInvite)
                .thenComparing(TeamMemberDTO::getJoinedAt, Comparator.nullsLast(Comparator.reverseOrder())));

        return members;
    }

    public BusinessOrganizationDto getOrganization() {
        UserEntity currentUser = resolveCurrentUser();
        String orgId = resolveOrgId(currentUser, null);
        return businessOrganizationRepository.findByIdAndDeletedAtIsNull(orgId)
                .map(organizationMapper::toDto)
                .orElseThrow(() -> new NotFoundException("Organization", orgId));
    }

    public InviteDTO inviteMember(InviteDTO request) {
        UserEntity currentUser = resolveCurrentUser();
        String orgId = resolveOrgId(currentUser, null);
        assertCanManageMembers(currentUser);

        if (request == null) {
            throw new ValidationException(List.of("Invite payload is required"));
        }
        if (request.getEmail() == null || request.getEmail().isBlank()) {
            throw new ValidationException(List.of("Invite email is required"));
        }
        if (request.getRole() == null || request.getRole().isBlank()) {
            throw new ValidationException(List.of("Invite role is required"));
        }

        String normalizedRole = request.getRole().trim().toUpperCase(Locale.ROOT);
        validateRoleForManager(currentUser, normalizedRole);
        teamSecurityCodeService.assertTeamActionCodeValid(orgId, request.getTeamActionCode());

        String normalizedEmail = request.getEmail().trim();
        boolean existingMember = userJpaRepository.findByOrgIdAndDeletedAtIsNull(orgId).stream()
                .anyMatch(user -> user.getEmail() != null && user.getEmail().equalsIgnoreCase(normalizedEmail));

        if (existingMember) {
            throw new ValidationException("A team member with this email already exists.");
        }

        return inviteService.createInvite(orgId, currentUser.getId(), normalizedEmail, normalizedRole, request.getTeamActionCode());
    }

    @Transactional
    public TeamMemberDTO updateMemberRole(String memberId, String requestedRole) {
        UserEntity currentUser = resolveCurrentUser();
        String orgId = resolveOrgId(currentUser, null);
        assertCanManageMembers(currentUser);

        if (requestedRole == null || requestedRole.isBlank()) {
            throw new ValidationException(List.of("Role is required"));
        }

        UserEntity targetUser = userJpaRepository.findByIdAndOrgIdAndDeletedAtIsNull(memberId, orgId)
                .orElseThrow(() -> new NotFoundException("User", memberId));

        if (currentUser.getId().equals(targetUser.getId())) {
            throw new ValidationException("You cannot change your own role from this screen.");
        }
        if ("OWNER".equalsIgnoreCase(targetUser.getRole())) {
            throw new ForbiddenException("The owner role cannot be changed here.");
        }

        String normalizedRole = requestedRole.trim().toUpperCase(Locale.ROOT);
        validateRoleForManager(currentUser, normalizedRole);

        targetUser.setRole(normalizedRole);
        targetUser.setUpdatedBy(currentUser.getId());
        userJpaRepository.save(targetUser);

        return toTeamMemberDto(targetUser);
    }

    @Transactional
    public void removeMember(String memberId) {
        UserEntity currentUser = resolveCurrentUser();
        String orgId = resolveOrgId(currentUser, null);
        assertCanManageMembers(currentUser);

        UserEntity targetUser = userJpaRepository.findByIdAndOrgIdAndDeletedAtIsNull(memberId, orgId)
                .orElseThrow(() -> new NotFoundException("User", memberId));

        if (currentUser.getId().equals(targetUser.getId())) {
            throw new ValidationException("You cannot remove yourself from the organization.");
        }
        if ("OWNER".equalsIgnoreCase(targetUser.getRole())) {
            throw new ForbiddenException("The owner cannot be removed from this screen.");
        }

        targetUser.setStatus("DISABLED");
        targetUser.setDeletedAt(LocalDateTime.now());
        targetUser.setUpdatedBy(currentUser.getId());
        userJpaRepository.save(targetUser);
    }

    @Transactional
    public TokenResponse acceptInvite(String token) {
        UserEntity currentUser = resolveCurrentUser();
        TeamInvite invite = teamInviteRepository.findByToken(token)
                .orElseThrow(() -> new NotFoundException("Invite", token));

        if (!"PENDING".equalsIgnoreCase(invite.getStatus())) {
            throw new ValidationException("This invitation has already been used.");
        }
        if (invite.getExpiresAt() != null && invite.getExpiresAt().isBefore(Instant.now())) {
            invite.setStatus("EXPIRED");
            teamInviteRepository.save(invite);
            throw new ValidationException("This invitation has expired.");
        }
        if (currentUser.getEmail() == null || !currentUser.getEmail().equalsIgnoreCase(invite.getEmail())) {
            throw new ForbiddenException("This invitation was sent to a different email address.");
        }

        currentUser.setOrgId(invite.getOrgId());
        currentUser.setRole(invite.getRole());
        currentUser.setStatus("ACTIVE");
        currentUser.setOnboardingComplete(true);
        userJpaRepository.save(currentUser);

        invite.setStatus("ACCEPTED");
        teamInviteRepository.save(invite);

        return authService.tokenForUser(currentUser.getId());
    }

    private UserEntity resolveCurrentUser() {
        String contextUserId = OrgContext.getUserId();
        if (contextUserId == null || contextUserId.isBlank()) {
            throw new UnauthorizedException("Missing user context");
        }

        return userJpaRepository.findByIdAndDeletedAtIsNull(contextUserId)
                .orElseThrow(() -> new UnauthorizedException("Authenticated user could not be resolved"));
    }

    private String resolveOrgId(UserEntity currentUser, String fallbackOrgId) {
        String contextOrgId = trimToNull(OrgContext.getOrgId());
        if (contextOrgId != null) {
            assertOrgAccess(currentUser, contextOrgId);
            return contextOrgId;
        }

        String userOrgId = trimToNull(currentUser.getOrgId());
        if (userOrgId != null) {
            return userOrgId;
        }

        String requestedOrgId = trimToNull(fallbackOrgId);
        if (requestedOrgId != null) {
            assertOrgAccess(currentUser, requestedOrgId);
            return requestedOrgId;
        }

        throw new UnauthorizedException("Missing organization context");
    }

    private void assertOrgAccess(UserEntity currentUser, String orgId) {
        if (orgId.equals(currentUser.getOrgId())) {
            return;
        }

        organizationJpaRepository.findByIdAndCreatedByAndDeletedAtIsNull(orgId, currentUser.getId())
                .orElseThrow(() -> new ForbiddenException("You do not have access to this organization."));
    }

    private void assertCanManageMembers(UserEntity currentUser) {
        if (!"ACTIVE".equalsIgnoreCase(currentUser.getStatus())) {
            throw new UnauthorizedException("Only active members can manage the team.");
        }
        if (!"OWNER".equalsIgnoreCase(currentUser.getRole()) && !"ADMIN".equalsIgnoreCase(currentUser.getRole())) {
            throw new ForbiddenException("Only owners and admins can manage the team.");
        }
    }

    private void validateRoleForManager(UserEntity currentUser, String requestedRole) {
        if (!MANAGEABLE_ROLES.contains(requestedRole)) {
            throw new ValidationException("Unsupported team role: " + requestedRole);
        }
        if ("ADMIN".equalsIgnoreCase(currentUser.getRole()) && "ADMIN".equals(requestedRole)) {
            throw new ForbiddenException("Admins cannot grant the admin role.");
        }
    }

    private TeamMemberDTO toTeamMemberDto(UserEntity user) {
        return TeamMemberDTO.builder()
                .id(user.getId())
                .name(user.getName())
                .email(user.getEmail())
                .role(user.getRole())
                .status(user.getStatus())
                .joinedAt(user.getCreatedAt())
                .lastLoginAt(user.getLastLoginAt())
                .pendingInvite(false)
                .build();
    }

    private LocalDateTime toLocalDateTime(Instant instant) {
        return instant == null ? null : LocalDateTime.ofInstant(instant, ZoneOffset.UTC);
    }

    private String trimToNull(String value) {
        if (value == null) {
            return null;
        }

        String trimmed = value.trim();
        return trimmed.isBlank() ? null : trimmed;
    }
}
