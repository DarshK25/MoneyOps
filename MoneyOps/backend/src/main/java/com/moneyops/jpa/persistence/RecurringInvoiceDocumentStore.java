package com.moneyops.jpa.persistence;

import com.moneyops.invoices.entity.RecurringInvoice;
import com.moneyops.jpa.entity.RecurringInvoiceEntity;
import com.moneyops.jpa.repository.RecurringInvoiceJpaRepository;
import com.moneyops.jpa.util.DocumentJsonMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Collectors;

@Component
@RequiredArgsConstructor
public class RecurringInvoiceDocumentStore {

    private final RecurringInvoiceJpaRepository recurringInvoiceJpaRepository;
    private final DocumentJsonMapper documentJsonMapper;

    public RecurringInvoice save(RecurringInvoice recurring) {
        if (recurring.getId() == null || recurring.getId().isBlank()) {
            recurring.setId(UUID.randomUUID().toString());
        }
        if (recurring.getCreatedAt() == null) {
            recurring.setCreatedAt(LocalDateTime.now());
        }
        recurring.setUpdatedAt(LocalDateTime.now());

        RecurringInvoiceEntity entity = recurringInvoiceJpaRepository
                .findByIdAndOrgIdAndDeletedAtIsNull(recurring.getId(), recurring.getOrgId())
                .orElseGet(RecurringInvoiceEntity::new);
        syncColumns(entity, recurring);
        entity.setDocumentData(documentJsonMapper.toJson(recurring));
        recurringInvoiceJpaRepository.save(entity);
        return recurring;
    }

    public Optional<RecurringInvoice> findByIdAndOrgId(String id, String orgId) {
        return recurringInvoiceJpaRepository.findByIdAndOrgIdAndDeletedAtIsNull(id, orgId)
                .map(this::toDocument);
    }

    public List<RecurringInvoice> findActiveByOrgId(String orgId) {
        return recurringInvoiceJpaRepository.findByOrgIdAndIsActiveTrueAndDeletedAtIsNull(orgId).stream()
                .map(this::toDocument)
                .collect(Collectors.toList());
    }

    public List<RecurringInvoice> findDueActive(LocalDate onOrBefore) {
        return recurringInvoiceJpaRepository
                .findByIsActiveTrueAndDeletedAtIsNullAndLastGeneratedLessThanEqual(onOrBefore).stream()
                .map(this::toDocument)
                .collect(Collectors.toList());
    }

    private RecurringInvoice toDocument(RecurringInvoiceEntity entity) {
        RecurringInvoice doc = documentJsonMapper.fromJson(entity.getDocumentData(), RecurringInvoice.class);
        if (doc == null) {
            doc = new RecurringInvoice();
        }
        syncDocumentFromColumns(doc, entity);
        return doc;
    }

    private void syncColumns(RecurringInvoiceEntity entity, RecurringInvoice recurring) {
        entity.setId(recurring.getId());
        entity.setOrgId(recurring.getOrgId());
        entity.setClientId(recurring.getClientId());
        entity.setIsActive(recurring.getIsActive() != null ? recurring.getIsActive() : Boolean.TRUE);
        entity.setFrequency(recurring.getFrequency());
        entity.setInterval(recurring.getInterval());
        entity.setStartDate(recurring.getStartDate());
        entity.setEndDate(recurring.getEndDate());
        entity.setLastGenerated(recurring.getLastGenerated());
        entity.setCurrency(recurring.getCurrency() != null ? recurring.getCurrency() : "INR");
        entity.setPaymentTerms(recurring.getPaymentTerms());
        entity.setCreatedAt(recurring.getCreatedAt());
        entity.setUpdatedAt(recurring.getUpdatedAt());
        entity.setDeletedAt(recurring.getDeletedAt());
    }

    private void syncDocumentFromColumns(RecurringInvoice doc, RecurringInvoiceEntity entity) {
        doc.setId(entity.getId());
        doc.setOrgId(entity.getOrgId());
        doc.setClientId(entity.getClientId());
        doc.setIsActive(entity.getIsActive());
        doc.setFrequency(entity.getFrequency());
        doc.setInterval(entity.getInterval());
        doc.setStartDate(entity.getStartDate());
        doc.setEndDate(entity.getEndDate());
        doc.setLastGenerated(entity.getLastGenerated());
        doc.setCurrency(entity.getCurrency());
        doc.setPaymentTerms(entity.getPaymentTerms());
        doc.setCreatedAt(entity.getCreatedAt());
        doc.setUpdatedAt(entity.getUpdatedAt());
        doc.setDeletedAt(entity.getDeletedAt());
    }
}
