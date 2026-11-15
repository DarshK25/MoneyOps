package com.moneyops.organizations.service;

import com.moneyops.jpa.entity.OrganizationEntity;
import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.jpa.repository.UserJpaRepository;
import com.moneyops.organizations.dto.BusinessOrganizationDto;
import com.moneyops.organizations.mapper.OrganizationMapper;
import com.moneyops.organizations.repository.BusinessOrganizationRepository;
import com.moneyops.organizations.repository.RegulatoryProfileRepository;
import com.moneyops.organizations.validator.OrganizationValidator;
import com.moneyops.jpa.persistence.OrganizationDocumentStore;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.InjectMocks;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

import java.util.List;
import java.util.Optional;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.when;

@ExtendWith(MockitoExtension.class)
class OrganizationServiceTest {

    @Mock
    private OrganizationDocumentStore organizationStore;

    @Mock
    private UserJpaRepository userJpaRepository;

    @Mock
    private RegulatoryProfileRepository regulatoryRepository;

    @Mock
    private BusinessOrganizationRepository legacyOrgRepository;

    @Mock
    private OrganizationMapper mapper;

    @Mock
    private OrganizationValidator validator;

    @InjectMocks
    private OrganizationService organizationService;

    @Test
    void getMyOrganizationReturnsActiveOrganizationForOrgMember() {
        UserEntity user = new UserEntity();
        user.setId("user-1");
        user.setOrgId("org-1");

        OrganizationEntity organization = new OrganizationEntity();
        organization.setId("org-1");
        organization.setLegalName("MoneyOps Workspace");

        BusinessOrganizationDto dto = new BusinessOrganizationDto();
        dto.setId("org-1");
        dto.setLegalName("MoneyOps Workspace");

        when(userJpaRepository.findByIdAndDeletedAtIsNull("user-1")).thenReturn(Optional.of(user));
        when(organizationStore.findById("org-1")).thenReturn(Optional.of(organization));
        when(organizationStore.toDto(organization)).thenReturn(dto);

        BusinessOrganizationDto result = organizationService.getMyOrganization("user-1");

        assertEquals("org-1", result.getId());
        assertEquals("MoneyOps Workspace", result.getLegalName());
        verify(organizationStore).findById("org-1");
    }

    @Test
    void getMyOrganizationFallsBackToFirstCreatedOrgWhenUserHasNoOrg() {
        UserEntity user = new UserEntity();
        user.setId("user-2");
        user.setOrgId(null);

        OrganizationEntity created = new OrganizationEntity();
        created.setId("org-2");
        created.setLegalName("Created Workspace");

        BusinessOrganizationDto dto = new BusinessOrganizationDto();
        dto.setId("org-2");
        dto.setLegalName("Created Workspace");

        when(userJpaRepository.findByIdAndDeletedAtIsNull("user-2")).thenReturn(Optional.of(user));
        when(organizationStore.findAllByCreatedBy("user-2")).thenReturn(List.of(created));
        when(organizationStore.toDto(created)).thenReturn(dto);

        BusinessOrganizationDto result = organizationService.getMyOrganization("user-2");

        assertEquals("org-2", result.getId());
        verify(organizationStore).findAllByCreatedBy("user-2");
    }

    @Test
    void getMyOrganizationThrowsWhenUserHasNoOrgAndCreatedNone() {
        UserEntity user = new UserEntity();
        user.setId("user-3");
        user.setOrgId(null);

        when(userJpaRepository.findByIdAndDeletedAtIsNull("user-3")).thenReturn(Optional.of(user));
        when(organizationStore.findAllByCreatedBy("user-3")).thenReturn(List.of());

        assertThrows(Exception.class, () -> organizationService.getMyOrganization("user-3"));
    }
}
