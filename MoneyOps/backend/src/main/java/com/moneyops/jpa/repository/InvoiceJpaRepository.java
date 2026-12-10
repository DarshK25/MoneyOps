package com.moneyops.jpa.repository;

import com.moneyops.jpa.entity.InvoiceEntity;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.Pageable;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;
import org.springframework.stereotype.Repository;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.Collection;
import java.util.List;
import java.util.Optional;

@Repository
public interface InvoiceJpaRepository extends JpaRepository<InvoiceEntity, String> {
    Optional<InvoiceEntity> findByIdAndOrgId(String id, String orgId);
    Optional<InvoiceEntity> findByIdAndOrgIdAndDeletedAtIsNull(String id, String orgId);
    List<InvoiceEntity> findByOrgId(String orgId);
    List<InvoiceEntity> findByOrgIdAndDeletedAtIsNull(String orgId);
    Page<InvoiceEntity> findByOrgIdAndDeletedAtIsNull(String orgId, Pageable pageable);
    long countByOrgIdAndDeletedAtIsNull(String orgId);
    Optional<InvoiceEntity> findByOrgIdAndInvoiceNumber(String orgId, String invoiceNumber);
    Optional<InvoiceEntity> findByOrgIdAndInvoiceNumberAndDeletedAtIsNull(String orgId, String invoiceNumber);
    Page<InvoiceEntity> findByOrgIdAndStatusAndDeletedAtIsNull(String orgId, String status, Pageable pageable);
    Page<InvoiceEntity> findByOrgIdAndClientIdAndDeletedAtIsNull(String orgId, String clientId, Pageable pageable);

    List<InvoiceEntity> findByOrgIdAndDeletedAtIsNullAndDueDateBeforeAndStatusNotIn(
            String orgId, LocalDate now, Collection<String> statuses);

    @Query("select i.status, count(i) from InvoiceEntity i " +
            "where i.orgId = :orgId and i.deletedAt is null group by i.status")
    List<Object[]> countByStatusGroupedByOrgId(@Param("orgId") String orgId);

    @Query("select coalesce(sum(i.totalAmount), 0) from InvoiceEntity i " +
            "where i.orgId = :orgId and i.deletedAt is null and i.status = 'PAID'")
    BigDecimal sumPaidAmountByOrgId(@Param("orgId") String orgId);

    long deleteByOrgId(String orgId);
}
