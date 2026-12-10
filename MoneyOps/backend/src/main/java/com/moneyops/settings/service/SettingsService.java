package com.moneyops.settings.service;

import com.moneyops.jpa.entity.OrganizationEntity;
import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.jpa.persistence.OrganizationDocumentStore;
import com.moneyops.jpa.repository.UserJpaRepository;
import com.moneyops.organizations.dto.BusinessOrganizationDto;
import com.moneyops.organizations.validator.OrganizationValidator;
import com.moneyops.settings.dto.*;
import com.moneyops.settings.entity.UserSettings;
import com.moneyops.settings.repository.UserSettingsRepository;
import com.moneyops.shared.utils.OrgContext;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;

@Service
@RequiredArgsConstructor
@Transactional
public class SettingsService {

    private final UserSettingsRepository userSettingsRepository;
    private final UserJpaRepository userJpaRepository;
    private final OrganizationDocumentStore organizationStore;
    private final OrganizationValidator validator;

    public SettingsResponseDto getSettings() {
        String userId = OrgContext.getUserId();
        String orgId = OrgContext.getOrgId();

        if (userId == null || userId.isBlank()) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "User context is missing");
        }
        if (orgId == null || orgId.isBlank()) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Organization context is missing");
        }

        UserEntity user = userJpaRepository.findByIdAndOrgIdAndDeletedAtIsNull(userId, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "User not found"));

        OrganizationEntity org = organizationStore.findById(orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Organization not found"));

        UserSettings userSettings = getOrCreateUserSettings(orgId, userId);

        SettingsResponseDto response = new SettingsResponseDto();
        response.setProfile(toProfileSettingsDto(user, userSettings));
        response.setBusiness(toBusinessSettingsDto(org));
        response.setNotifications(toNotificationSettingsDto(userSettings));
        response.setSecurity(toSecuritySettingsDto(org));
        response.setPermissions(toPermissionsDto(user));
        return response;
    }

    public SettingsResponseDto updateSettings(SettingsUpdateRequestDto request) {
        String section = request.getSection();
        if (section == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Section is required");
        }

        return switch (section) {
            case "profile" -> updateProfile(request.getProfile());
            case "business" -> updateBusiness(request.getBusiness());
            case "notifications" -> updateNotifications(request.getNotifications());
            default -> throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Invalid section: " + section);
        };
    }

    private SettingsResponseDto updateProfile(ProfileSettingsDto profile) {
        if (profile == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Profile data is required");
        }

        String userId = OrgContext.getUserId();
        String orgId = OrgContext.getOrgId();

        UserEntity user = userJpaRepository.findByIdAndOrgIdAndDeletedAtIsNull(userId, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "User not found"));

        UserSettings userSettings = getOrCreateUserSettings(orgId, userId);

        userSettings.setFirstName(profile.getFirstName());
        userSettings.setLastName(profile.getLastName());
        userSettings.setProfessionalTitle(profile.getProfessionalTitle());
        userSettings.setPhone(profile.getPhone());
        userSettingsRepository.save(userSettings);

        String fullName = List.of(profile.getFirstName(), profile.getLastName()).stream()
                .filter(s -> s != null && !s.isBlank())
                .reduce((a, b) -> a + " " + b)
                .orElse(null);
        user.setName(fullName);
        user.setPhone(profile.getPhone());
        userJpaRepository.save(user);

        return getSettings();
    }

    private SettingsResponseDto updateBusiness(BusinessSettingsDto business) {
        if (business == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Business data is required");
        }

        String userId = OrgContext.getUserId();
        String orgId = OrgContext.getOrgId();

        UserEntity user = userJpaRepository.findByIdAndOrgIdAndDeletedAtIsNull(userId, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "User not found"));

        if (!isOwner(user)) {
            throw new ResponseStatusException(HttpStatus.FORBIDDEN, "Only owner can update business settings");
        }

        OrganizationEntity org = organizationStore.findById(orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Organization not found"));

        BusinessOrganizationDto orgDto = toBusinessOrgDto(business);
        orgDto.setId(org.getId());
        validator.validate(orgDto);
        organizationStore.saveFromDto(orgDto, userId);

        return getSettings();
    }

    private SettingsResponseDto updateNotifications(NotificationSettingsDto notifications) {
        if (notifications == null) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "Notification data is required");
        }

        String userId = OrgContext.getUserId();
        String orgId = OrgContext.getOrgId();

        UserSettings userSettings = getOrCreateUserSettings(orgId, userId);

        userSettings.setInvoiceDue(notifications.isInvoiceDue());
        userSettings.setPaymentReceived(notifications.isPaymentReceived());
        userSettings.setClientUpdates(notifications.isClientUpdates());
        userSettings.setWeeklyReport(notifications.isWeeklyReport());
        userSettings.setSystemAlerts(notifications.isSystemAlerts());
        userSettingsRepository.save(userSettings);

        return getSettings();
    }

    private UserSettings getOrCreateUserSettings(String orgId, String userId) {
        return userSettingsRepository.findByOrgIdAndUserId(orgId, userId)
                .orElseGet(() -> userSettingsRepository.save(
                        UserSettings.builder().orgId(orgId).userId(userId).build()));
    }

    private boolean isOwner(UserEntity user) {
        return "OWNER".equalsIgnoreCase(user.getRole());
    }

    private ProfileSettingsDto toProfileSettingsDto(UserEntity user, UserSettings userSettings) {
        ProfileSettingsDto dto = new ProfileSettingsDto();
        dto.setFirstName(userSettings.getFirstName() != null ? userSettings.getFirstName() : (user.getName() != null && user.getName().contains(" ") ? user.getName().substring(0, user.getName().indexOf(" ")) : user.getName()));
        dto.setLastName(userSettings.getLastName() != null ? userSettings.getLastName() : (user.getName() != null && user.getName().contains(" ") ? user.getName().substring(user.getName().indexOf(" ") + 1) : null));
        dto.setEmail(user.getEmail());
        dto.setPhone(userSettings.getPhone() != null ? userSettings.getPhone() : user.getPhone());
        dto.setProfessionalTitle(userSettings.getProfessionalTitle());
        return dto;
    }

    private BusinessSettingsDto toBusinessSettingsDto(OrganizationEntity org) {
        BusinessOrganizationDto src = organizationStore.toDto(org);
        BusinessSettingsDto dto = new BusinessSettingsDto();
        if (src == null) {
            return dto;
        }
        dto.setId(src.getId());
        dto.setLegalName(src.getLegalName());
        dto.setTradingName(src.getTradingName());
        dto.setBusinessType(src.getBusinessType());
        dto.setIndustry(src.getIndustry());
        dto.setRegistrationDate(src.getRegistrationDate());
        dto.setAnnualTurnoverRange(src.getAnnualTurnoverRange());
        dto.setPrimaryEmail(src.getPrimaryEmail());
        dto.setPrimaryPhone(src.getPrimaryPhone());
        dto.setWebsite(src.getWebsite());
        dto.setEmployeeCount(src.getEmployeeCount());
        dto.setRegisteredAddress(src.getRegisteredAddress());
        dto.setPincode(src.getPincode());
        dto.setPanNumber(src.getPanNumber());
        dto.setStateOfRegistration(src.getStateOfRegistration());
        dto.setGstRegistered(src.getGstRegistered());
        dto.setGstin(src.getGstin());
        dto.setGstFilingFrequency(src.getGstFilingFrequency());
        dto.setTanNumber(src.getTanNumber());
        dto.setCin(src.getCin());
        dto.setLlpin(src.getLlpin());
        dto.setMsmeNumber(src.getMsmeNumber());
        dto.setIecCode(src.getIecCode());
        dto.setProfessionalTaxReg(src.getProfessionalTaxReg());
        dto.setPrimaryActivity(src.getPrimaryActivity());
        dto.setTargetMarket(src.getTargetMarket());
        dto.setKeyProducts(src.getKeyProducts());
        dto.setCurrentChallenges(src.getCurrentChallenges());
        dto.setAccountingMethod(src.getAccountingMethod());
        dto.setFinancialYearStartMonth(src.getFinancialYearStartMonth());
        dto.setPreferredLanguage(src.getPreferredLanguage());
        dto.setCurrency(src.getCurrency() != null ? src.getCurrency() : "INR");
        return dto;
    }

    private NotificationSettingsDto toNotificationSettingsDto(UserSettings userSettings) {
        NotificationSettingsDto dto = new NotificationSettingsDto();
        dto.setInvoiceDue(userSettings.isInvoiceDue());
        dto.setPaymentReceived(userSettings.isPaymentReceived());
        dto.setClientUpdates(userSettings.isClientUpdates());
        dto.setWeeklyReport(userSettings.isWeeklyReport());
        dto.setSystemAlerts(userSettings.isSystemAlerts());
        return dto;
    }

    private SecuritySettingsDto toSecuritySettingsDto(OrganizationEntity org) {
        String teamActionCodeHash = organizationStore.getTeamActionCodeHash(org);
        SecuritySettingsDto dto = new SecuritySettingsDto();
        dto.setClerkManagedAuth(true);
        dto.setTeamSecurityCodeConfigured(teamActionCodeHash != null && !teamActionCodeHash.isBlank());
        dto.setDeleteRequiresTeamActionCode(true);
        return dto;
    }

    private SettingsPermissionsDto toPermissionsDto(UserEntity user) {
        SettingsPermissionsDto dto = new SettingsPermissionsDto();
        dto.setCanEditBusiness(isOwner(user));
        dto.setCanDeleteAccount(isOwner(user));
        return dto;
    }

    private com.moneyops.organizations.dto.BusinessOrganizationDto toBusinessOrgDto(BusinessSettingsDto dto) {
        com.moneyops.organizations.dto.BusinessOrganizationDto orgDto = new com.moneyops.organizations.dto.BusinessOrganizationDto();
        orgDto.setId(dto.getId());
        orgDto.setLegalName(dto.getLegalName());
        orgDto.setTradingName(dto.getTradingName());
        orgDto.setBusinessType(dto.getBusinessType());
        orgDto.setIndustry(dto.getIndustry());
        orgDto.setRegistrationDate(dto.getRegistrationDate());
        orgDto.setAnnualTurnoverRange(dto.getAnnualTurnoverRange());
        orgDto.setPrimaryEmail(dto.getPrimaryEmail());
        orgDto.setPrimaryPhone(dto.getPrimaryPhone());
        orgDto.setWebsite(dto.getWebsite());
        orgDto.setEmployeeCount(dto.getEmployeeCount());
        orgDto.setRegisteredAddress(dto.getRegisteredAddress());
        orgDto.setPincode(dto.getPincode());
        orgDto.setPanNumber(dto.getPanNumber());
        orgDto.setStateOfRegistration(dto.getStateOfRegistration());
        orgDto.setGstRegistered(dto.getGstRegistered());
        orgDto.setGstin(dto.getGstin());
        orgDto.setGstFilingFrequency(dto.getGstFilingFrequency());
        orgDto.setTanNumber(dto.getTanNumber());
        orgDto.setCin(dto.getCin());
        orgDto.setLlpin(dto.getLlpin());
        orgDto.setMsmeNumber(dto.getMsmeNumber());
        orgDto.setIecCode(dto.getIecCode());
        orgDto.setProfessionalTaxReg(dto.getProfessionalTaxReg());
        orgDto.setPrimaryActivity(dto.getPrimaryActivity());
        orgDto.setTargetMarket(dto.getTargetMarket());
        orgDto.setKeyProducts(dto.getKeyProducts());
        orgDto.setCurrentChallenges(dto.getCurrentChallenges());
        orgDto.setAccountingMethod(dto.getAccountingMethod());
        orgDto.setFinancialYearStartMonth(dto.getFinancialYearStartMonth());
        orgDto.setPreferredLanguage(dto.getPreferredLanguage());
        orgDto.setCurrency(dto.getCurrency());
        return orgDto;
    }
}
