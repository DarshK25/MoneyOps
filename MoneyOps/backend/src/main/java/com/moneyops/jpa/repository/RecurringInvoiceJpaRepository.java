package com.moneyops.jpa.repository;

import com.moneyops.jpa.entity.RecurringInvoiceEntity;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.stereotype.Repository;

import java.time.LocalDate;
import java.util.List;
import java.util.Optional;

@Repository
public interface RecurringInvoiceJpaRepository extends JpaRepository<RecurringInvoiceEntity, String> {

    Optional<RecurringInvoiceEntity> findByIdAndOrgIdAndDeletedAtIsNull(String id, String orgId);

    List<RecurringInvoiceEntity> findByOrgIdAndIsActiveTrueAndDeletedAtIsNull(String orgId);

    List<RecurringInvoiceEntity> findByIsActiveTrueAndDeletedAtIsNullAndLastGeneratedLessThanEqual(LocalDate date);

    long deleteByOrgId(String orgId);
}
