package com.moneyops.jpa.entity;

import com.moneyops.jpa.converter.StringToUuidConverter;
import jakarta.persistence.*;
import lombok.Data;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

import java.time.LocalDate;
import java.time.LocalDateTime;

@Entity
@Table(name = "recurring_invoices")
@Data
public class RecurringInvoiceEntity {

    @Id
    @Convert(converter = StringToUuidConverter.class)
    private String id;

    @Column(name = "org_id")
    @Convert(converter = StringToUuidConverter.class)
    private String orgId;

    @Column(name = "client_id")
    @Convert(converter = StringToUuidConverter.class)
    private String clientId;

    @Column(name = "is_active")
    private Boolean isActive;

    private String frequency;

    @Column(name = "recurring_interval")
    private Integer interval;

    @Column(name = "start_date")
    private LocalDate startDate;

    @Column(name = "end_date")
    private LocalDate endDate;

    @Column(name = "last_generated")
    private LocalDate lastGenerated;

    private String currency;

    @Column(name = "payment_terms")
    private Integer paymentTerms;

    @Column(name = "created_at")
    private LocalDateTime createdAt;

    @Column(name = "updated_at")
    private LocalDateTime updatedAt;

    @Column(name = "deleted_at")
    private LocalDateTime deletedAt;

    @JdbcTypeCode(SqlTypes.JSON)
    @Column(name = "document_data")
    private String documentData;
}
