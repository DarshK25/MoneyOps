package com.moneyops.security.team;

import com.moneyops.email.EmailService;
import com.moneyops.jpa.entity.OrganizationEntity;
import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.jpa.persistence.OrganizationDocumentStore;
import com.moneyops.jpa.repository.UserJpaRepository;
import com.moneyops.shared.exceptions.UnauthorizedException;
import com.moneyops.shared.exceptions.ValidationException;
import com.moneyops.users.entity.Invite;
import com.moneyops.users.repository.InviteRepository;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;

@Service
@RequiredArgsConstructor
@Slf4j
public class TeamSecurityCodeService {

    private final OrganizationDocumentStore organizationStore;
    private final PasswordEncoder passwordEncoder;
    private final EmailService emailService;
    private final InviteRepository inviteRepository;
    private final UserJpaRepository userJpaRepository;

    public void assertTeamActionCodeConfigured(String orgId) {
        OrganizationEntity org = getOrgOrThrow(orgId);
        String hash = organizationStore.getTeamActionCodeHash(org);
        if (hash == null || hash.isBlank()) {
            throw new ValidationException("Team security code is not configured for this workspace.");
        }
    }

    public void assertTeamActionCodeValid(String orgId, String rawTeamCode) {
        OrganizationEntity org = getOrgOrThrow(orgId);
        String storedHash = organizationStore.getTeamActionCodeHash(org);
        if (storedHash == null || storedHash.isBlank()) {
            // Optional workspace PIN: only enforce once the owner explicitly configures one in Settings.
            return;
        }

        if (rawTeamCode == null || rawTeamCode.isBlank()) {
            throw new ValidationException("Team security code is required.");
        }

        if (!passwordEncoder.matches(rawTeamCode, storedHash)) {
            throw new ValidationException("Invalid team security code.");
        }
    }

    @Transactional
    public void setOrUpdateTeamActionCode(String orgId, String rawTeamCode, String oldRawTeamCode) {
        if (rawTeamCode == null || rawTeamCode.isBlank()) {
            throw new ValidationException("Team security code cannot be empty.");
        }
        if (rawTeamCode.length() < 4) {
            throw new ValidationException("Team security code must be at least 4 characters.");
        }

        OrganizationEntity org = getOrgOrThrow(orgId);
        String existingHash = organizationStore.getTeamActionCodeHash(org);
        boolean isUpdate = existingHash != null && !existingHash.isBlank();

        if (isUpdate) {
            if (oldRawTeamCode == null || oldRawTeamCode.isBlank()) {
                throw new ValidationException("Old team security code is required to update.");
            }
            if (!passwordEncoder.matches(oldRawTeamCode, existingHash)) {
                throw new ValidationException("Old team security code is incorrect.");
            }
        }

        organizationStore.setTeamActionCodeHash(org, passwordEncoder.encode(rawTeamCode));
        organizationStore.saveEntity(org);
        log.info("Team security code {} for organization {}", isUpdate ? "updated" : "set", orgId);

        if (isUpdate) {
            notifyMembersOfCodeChange(orgId, rawTeamCode, org.getLegalName());
        }
    }

    private void notifyMembersOfCodeChange(String orgId, String newTeamCode, String orgName) {
        try {
            List<UserEntity> acceptedMembers = userJpaRepository.findByOrgIdAndStatusAndDeletedAtIsNull(orgId, "ACTIVE");

            for (UserEntity member : acceptedMembers) {
                if ("OWNER".equalsIgnoreCase(member.getRole())) {
                    continue;
                }
                try {
                    String subject = "Team Security Code Updated - " + (orgName != null ? orgName : "MoneyOps");
                    String htmlContent = buildSecurityCodeChangeEmailContent(newTeamCode, orgName);
                    sendSecurityCodeChangeEmail(member.getEmail(), subject, htmlContent);
                } catch (Exception e) {
                    log.error("Failed to send security code change notification to {}: {}", member.getEmail(), e.getMessage());
                }
            }
        } catch (Exception e) {
            log.error("Failed to notify members of code change for organization {}: {}", orgId, e.getMessage());
        }
    }

    private void sendSecurityCodeChangeEmail(String toEmail, String subject, String htmlContent) {
        log.info("Sending security code change notification to {}", toEmail);
        emailService.sendSecurityCodeChangeEmail(toEmail, subject, htmlContent);
    }

    private String buildSecurityCodeChangeEmailContent(String newTeamCode, String orgName) {
        return "<div style='font-family: sans-serif; max-width: 600px; margin: auto; padding: 20px; border: 1px solid #eee; border-radius: 10px;'>" +
               "  <h2 style='color: #4CBB17;'>Team Security Code Updated</h2>" +
               "  <p>The team security code for <strong>" + (orgName != null ? orgName : "your organization") + "</strong> has been changed.</p>" +
               "  <p>Your new team security code (required to create invoices/clients) is:</p>" +
               "  <div style='background-color: #f9f9f9; padding: 15px; border-radius: 8px; margin: 20px 0; text-align: center;'>" +
               "    <h1 style='margin: 10px 0; letter-spacing: 3px; color: #333;'><strong>" + newTeamCode + "</strong></h1>" +
               "  </div>" +
               "  <p style='color: #666; font-size: 14px;'>Please save this code in a secure location. You will need it to perform team actions.</p>" +
               "  <p style='margin-top: 20px; font-size: 12px; color: #999;'>For security, only team members can use this code to create clients and invoices.</p>" +
               "</div>";
    }

    private OrganizationEntity getOrgOrThrow(String orgId) {
        return organizationStore.findById(orgId)
                .orElseThrow(() -> new UnauthorizedException("Organization not found."));
    }
}
