package com.moneyops.jpa.repository;

import com.moneyops.jpa.entity.BudgetEntity;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.util.List;
import java.util.Optional;

@Repository
public interface BudgetJpaRepository extends JpaRepository<BudgetEntity, String> {

    Optional<BudgetEntity> findByIdAndOrgIdAndDeletedAtIsNull(String id, String orgId);

    List<BudgetEntity> findByOrgIdAndDeletedAtIsNullOrderByCreatedAtDesc(String orgId);

    long deleteByOrgId(String orgId);
}
