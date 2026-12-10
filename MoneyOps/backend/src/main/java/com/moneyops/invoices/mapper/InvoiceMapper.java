// src/main/java/com/moneyops/invoices/mapper/InvoiceMapper.java
package com.moneyops.invoices.mapper;

import com.moneyops.invoices.dto.InvoiceDto;
import com.moneyops.invoices.dto.InvoiceItemDto;
import com.moneyops.invoices.entity.Invoice;
import com.moneyops.invoices.entity.InvoiceItem;
import com.moneyops.invoices.entity.InvoiceStatus;

import org.springframework.stereotype.Component;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.util.UUID;
import java.util.stream.Collectors;

@Component
public class InvoiceMapper {

    public InvoiceDto toDto(Invoice invoice) {
        InvoiceDto dto = new InvoiceDto();
        dto.setId(invoice.getId());
        dto.setOrgId(invoice.getOrgId());
        dto.setInvoiceNumber(invoice.getInvoiceNumber());
        dto.setClientId(invoice.getClientId());
        dto.setClientName(invoice.getClientName());
        dto.setClientEmail(invoice.getClientEmail());
        dto.setClientCompany(invoice.getClientCompany());
        dto.setClientPhone(invoice.getClientPhone());
        dto.setIssueDate(invoice.getIssueDate());
        dto.setDueDate(invoice.getDueDate());
        dto.setStatus(invoice.getStatus().name());
        dto.setPaymentStatus(resolvePaymentStatus(invoice));
        dto.setSubtotal(invoice.getSubtotal());
        dto.setGstTotal(invoice.getGstTotal());
        dto.setTotalAmount(invoice.getTotalAmount());
        dto.setAmountPaid(invoice.getAmountPaid());
        dto.setBalanceDue(invoice.getBalanceDue());
        dto.setCurrency(invoice.getCurrency());
        dto.setPaymentDate(invoice.getPaymentDate());
        dto.setNotes(invoice.getNotes());
        dto.setTermsAndConditions(invoice.getTermsAndConditions());
        dto.setIdempotencyKey(invoice.getIdempotencyKey());
        dto.setVoiceContext(invoice.getVoiceContext());
        dto.setCreatedByEmail(invoice.getCreatedByEmail());
        dto.setCreatedByRole(invoice.getCreatedByRole());
        dto.setSource(invoice.getSource());
        if (invoice.getItems() != null) {
            dto.setItems(invoice.getItems().stream()
                    .map(this::toItemDto)
                    .collect(Collectors.toList()));
        }
        return dto;
    }

    /**
     * Derives payment state so clients do not have to guess from a possibly
     * missing paymentDate (legacy migrated rows were marked PAID with no date).
     */
    private String resolvePaymentStatus(Invoice invoice) {
        if (invoice.getStatus() == InvoiceStatus.PAID) {
            return "PAID";
        }
        BigDecimal amountPaid = invoice.getAmountPaid();
        if (amountPaid != null && amountPaid.compareTo(BigDecimal.ZERO) > 0) {
            return "PARTIAL";
        }
        return "UNPAID";
    }

    public Invoice toEntity(InvoiceDto dto) {
        Invoice invoice = new Invoice();
        if (dto.getId() != null) {
            invoice.setId(dto.getId());
        }
        invoice.setOrgId(dto.getOrgId());
        invoice.setInvoiceNumber(dto.getInvoiceNumber());
        invoice.setClientId(dto.getClientId());
        invoice.setClientName(dto.getClientName());
        invoice.setClientEmail(dto.getClientEmail());
        invoice.setClientCompany(dto.getClientCompany());
        invoice.setClientPhone(dto.getClientPhone());
        invoice.setIssueDate(dto.getIssueDate());
        invoice.setDueDate(dto.getDueDate());
        if (dto.getStatus() != null) {
            invoice.setStatus(InvoiceStatus.valueOf(dto.getStatus()));
        }
        invoice.setSubtotal(dto.getSubtotal());
        invoice.setGstTotal(dto.getGstTotal());
        invoice.setTotalAmount(dto.getTotalAmount());
        invoice.setAmountPaid(dto.getAmountPaid() != null ? dto.getAmountPaid() : BigDecimal.ZERO);
        invoice.setBalanceDue(dto.getBalanceDue());
        invoice.setCurrency(dto.getCurrency());
        invoice.setPaymentDate(dto.getPaymentDate());
        invoice.setNotes(dto.getNotes());
        invoice.setTermsAndConditions(dto.getTermsAndConditions());
        invoice.setIdempotencyKey(dto.getIdempotencyKey());
        invoice.setVoiceContext(dto.getVoiceContext());
        if (dto.getCreatedByEmail() != null) invoice.setCreatedByEmail(dto.getCreatedByEmail());
        if (dto.getCreatedByRole() != null) invoice.setCreatedByRole(dto.getCreatedByRole());
        if (dto.getSource() != null) invoice.setSource(dto.getSource());
        if (dto.getItems() != null) {
            invoice.setItems(dto.getItems().stream()
                    .map(itemDto -> toItemEntity(itemDto, invoice))
                    .collect(Collectors.toList()));
        }
        return invoice;
    }

    public InvoiceItemDto toItemDto(InvoiceItem item) {
        InvoiceItemDto dto = new InvoiceItemDto();
        dto.setType(item.getType().name());
        dto.setDescription(item.getDescription());
        dto.setQuantity(item.getQuantity());
        dto.setRate(item.getRate());
        dto.setGstPercent(item.getGstPercent());
        dto.setLineSubtotal(item.getLineSubtotal());
        dto.setLineGst(item.getLineGst());
        dto.setLineTotal(item.getLineTotal());
        return dto;
    }

    public InvoiceItem toItemEntity(InvoiceItemDto dto, Invoice invoice) {
        InvoiceItem item = new InvoiceItem();
        item.setType(InvoiceItem.ItemType.valueOf(dto.getType()));
        item.setDescription(dto.getDescription());
        item.setQuantity(dto.getQuantity());
        item.setRate(dto.getRate());
        item.setGstPercent(dto.getGstPercent());
        item.setLineSubtotal(dto.getLineSubtotal());
        item.setLineGst(dto.getLineGst());
        item.setLineTotal(dto.getLineTotal());
        return item;
    }
}