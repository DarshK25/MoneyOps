package com.moneyops.invoices.dto;

import lombok.Data;

import java.math.BigDecimal;

/**
 * Org-wide invoice aggregates. Computed with repository queries so the values
 * are not limited to the currently visible page.
 */
@Data
public class InvoiceSummaryDto {
    private long total;
    private long paid;
    private long pending;
    private long overdue;
    private long cancelled;
    private BigDecimal paidAmount = BigDecimal.ZERO;
}
