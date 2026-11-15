package com.moneyops.jpa.persistence;

import com.moneyops.budgets.entity.Budget;
import com.moneyops.jpa.entity.BudgetEntity;
import com.moneyops.jpa.repository.BudgetJpaRepository;
import com.moneyops.jpa.util.DocumentJsonMapper;
import lombok.RequiredArgsConstructor;
import org.springframework.stereotype.Component;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Collectors;

@Component
@RequiredArgsConstructor
public class BudgetDocumentStore {

    private final BudgetJpaRepository budgetJpaRepository;
    private final DocumentJsonMapper documentJsonMapper;

    public Budget save(Budget budget) {
        if (budget.getId() == null || budget.getId().isBlank()) {
            budget.setId(UUID.randomUUID().toString());
        }
        if (budget.getCreatedAt() == null) {
            budget.setCreatedAt(LocalDateTime.now());
        }
        budget.setUpdatedAt(LocalDateTime.now());

        BudgetEntity entity = budgetJpaRepository
                .findByIdAndOrgIdAndDeletedAtIsNull(budget.getId(), budget.getOrgId())
                .orElseGet(BudgetEntity::new);
        syncColumns(entity, budget);
        entity.setDocumentData(documentJsonMapper.toJson(budget));
        budgetJpaRepository.save(entity);
        return budget;
    }

    public Optional<Budget> findByIdAndOrgId(String id, String orgId) {
        return budgetJpaRepository.findByIdAndOrgIdAndDeletedAtIsNull(id, orgId)
                .map(this::toDocument);
    }

    public List<Budget> findAllByOrgIdOrderByCreatedAtDesc(String orgId) {
        return budgetJpaRepository.findByOrgIdAndDeletedAtIsNullOrderByCreatedAtDesc(orgId).stream()
                .map(this::toDocument)
                .collect(Collectors.toList());
    }

    private Budget toDocument(BudgetEntity entity) {
        Budget doc = documentJsonMapper.fromJson(entity.getDocumentData(), Budget.class);
        if (doc == null) {
            doc = new Budget();
        }
        syncDocumentFromColumns(doc, entity);
        return doc;
    }

    private void syncColumns(BudgetEntity entity, Budget budget) {
        entity.setId(budget.getId());
        entity.setOrgId(budget.getOrgId());
        entity.setName(budget.getName());
        entity.setPeriod(budget.getPeriod());
        entity.setStartDate(budget.getStartDate());
        entity.setEndDate(budget.getEndDate());
        entity.setCreatedBy(budget.getCreatedBy());
        entity.setUpdatedBy(budget.getUpdatedBy());
        entity.setCreatedAt(budget.getCreatedAt());
        entity.setUpdatedAt(budget.getUpdatedAt());
        entity.setDeletedAt(budget.getDeletedAt());
    }

    private void syncDocumentFromColumns(Budget doc, BudgetEntity entity) {
        doc.setId(entity.getId());
        doc.setOrgId(entity.getOrgId());
        doc.setName(entity.getName());
        doc.setPeriod(entity.getPeriod());
        doc.setStartDate(entity.getStartDate());
        doc.setEndDate(entity.getEndDate());
        doc.setCreatedBy(entity.getCreatedBy());
        doc.setUpdatedBy(entity.getUpdatedBy());
        doc.setCreatedAt(entity.getCreatedAt());
        doc.setUpdatedAt(entity.getUpdatedAt());
        doc.setDeletedAt(entity.getDeletedAt());
    }
}
