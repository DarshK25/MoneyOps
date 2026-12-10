// src/main/java/com/moneyops/invoices/dto/InvoiceDto.java
package com.moneyops.invoices.dto;

import com.moneyops.clients.dto.ClientDto;
import lombok.Data;
import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.List;

@Data
public class InvoiceDto {
    private String id;
    private String orgId;
    private String invoiceNumber;
    private String clientId;   // Standardized to String
    private String clientName;
    private String clientEmail;
    private String clientCompany;
    private String clientPhone;
    private ClientDto client;
    private LocalDate issueDate;
    private LocalDate dueDate;
    private String status;
    /**
     * Derived payment state: PAID / PARTIAL / UNPAID.
     * Kept separate from {@link #status} so the UI does not have to infer
     * payment state from a null payment date on legacy rows.
     */
    private String paymentStatus;
    private BigDecimal subtotal;
    private BigDecimal gstTotal;
    private BigDecimal totalAmount;
    private BigDecimal amountPaid;
    private BigDecimal balanceDue;
    private String currency;
    private LocalDate paymentDate;
    private String notes;
    private String termsAndConditions;
    private List<InvoiceItemDto> items;
    private String idempotencyKey;
    private com.moneyops.invoices.entity.Invoice.VoiceContext voiceContext;

    /**
     * Raw team security code (PIN) required for protected invoice creation.
     * Verified server-side against BCrypt hash stored in the org.
     */
    private String teamActionCode;

    /**
     * Source of the create action: MANUAL / AI / VOICE.
     */
    private String source;

    // Creator metadata for protected actions (sensitive auditability)
    private String createdByEmail;
    private String createdByRole;
}
