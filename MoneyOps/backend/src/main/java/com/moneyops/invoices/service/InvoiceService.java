// src/main/java/com/moneyops/invoices/service/InvoiceService.java
package com.moneyops.invoices.service;

import com.moneyops.jpa.persistence.ClientDocumentStore;
import com.moneyops.jpa.persistence.InvoiceDocumentStore;
import com.moneyops.jpa.persistence.OrganizationDocumentStore;
import com.lowagie.text.Document;
import com.lowagie.text.DocumentException;
import com.lowagie.text.Element;
import com.lowagie.text.FontFactory;
import com.lowagie.text.PageSize;
import com.lowagie.text.Paragraph;
import com.lowagie.text.Phrase;
import com.lowagie.text.pdf.PdfPCell;
import com.lowagie.text.pdf.PdfPTable;
import com.lowagie.text.pdf.PdfWriter;
import com.moneyops.invoices.dto.InvoiceDto;
import com.moneyops.invoices.dto.InvoiceItemDto;
import com.moneyops.invoices.dto.InvoiceSummaryDto;
import com.moneyops.invoices.entity.Invoice;
import com.moneyops.invoices.entity.InvoiceItem;
import com.moneyops.invoices.entity.InvoiceStatus;
import com.moneyops.invoices.mapper.InvoiceMapper;
import com.moneyops.clients.mapper.ClientMapper;
import com.moneyops.clients.dto.ClientDto;
import com.moneyops.invoices.validator.InvoiceValidator;
import org.springframework.beans.factory.annotation.Autowired;
import com.moneyops.email.EmailService;
import com.moneyops.events.producer.KafkaEventPublisher;
import com.moneyops.queue.RedisQueueConfig;
import com.moneyops.queue.RedisQueueService;
import com.moneyops.security.team.TeamActionAuthorizationService;
import com.moneyops.shared.exceptions.ValidationException;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.data.domain.Page;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Pageable;
import org.springframework.data.domain.Sort;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.math.BigDecimal;
import java.io.ByteArrayOutputStream;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Comparator;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;

@Slf4j
@Service
@RequiredArgsConstructor
@Transactional
public class InvoiceService {

    private final InvoiceDocumentStore invoiceStore;
    
    private final ClientDocumentStore clientStore;
    private final InvoiceMapper invoiceMapper;
    private final ClientMapper clientMapper;
    private final InvoiceValidator invoiceValidator;
    private final com.moneyops.audit.service.AuditLogService auditLogService;
    private final com.moneyops.transactions.service.TransactionService transactionService;
    private final TeamActionAuthorizationService teamActionAuthorizationService;
    private final EmailService emailService;
    private final OrganizationDocumentStore orgStore;
    private final RedisQueueService queueService;
    private final RedisQueueConfig queueConfig;

    // Optional: only present when Kafka is enabled. The publish helpers below
    // null-check it, so the service must still start when Kafka is off.
    @Autowired(required = false)
    private KafkaEventPublisher kafkaEventPublisher;

    // Outbox service for transactional event publishing (always required)
    private final com.moneyops.events.outbox.OutboxService outboxService;

    // Event topic constants
    private static final String TOPIC_INVOICE_EVENTS = "moneyops.invoice.events";
    private static final String TOPIC_PAYMENT_EVENTS = "moneyops.payment.events";

    public org.springframework.data.domain.Page<InvoiceDto> getAllInvoices(String orgId, int page, int size) {
        if (orgId == null || orgId.isBlank()) throw new com.moneyops.shared.exceptions.UnauthorizedException("Missing organization context");
        Pageable pageable = PageRequest.of(page, size, Sort.by(Sort.Direction.DESC, "createdAt"));
        Page<Invoice> invoicePage = invoiceStore.findAllByOrgId(orgId, pageable);
        List<InvoiceDto> dtoList = populateClientDetails(invoicePage.getContent(), orgId);
        return new org.springframework.data.domain.PageImpl<>(dtoList, pageable, invoicePage.getTotalElements());
    }

    public List<InvoiceDto> getAllInvoices(String orgId) {
        if (orgId == null || orgId.isBlank()) throw new com.moneyops.shared.exceptions.UnauthorizedException("Missing organization context");
        return populateClientDetails(invoiceStore.findAllByOrgId(orgId), orgId);
    }

    public InvoiceSummaryDto getInvoiceSummary(String orgId) {
        if (orgId == null || orgId.isBlank()) {
            throw new com.moneyops.shared.exceptions.UnauthorizedException("Missing organization context");
        }
        Map<String, Long> counts = invoiceStore.countByStatus(orgId);
        InvoiceSummaryDto summary = new InvoiceSummaryDto();
        summary.setPaid(counts.getOrDefault(InvoiceStatus.PAID.name(), 0L));
        summary.setOverdue(counts.getOrDefault(InvoiceStatus.OVERDUE.name(), 0L));
        summary.setCancelled(counts.getOrDefault(InvoiceStatus.CANCELLED.name(), 0L));
        // Pending deliberately excludes CANCELLED (and PAID/OVERDUE).
        summary.setPending(counts.getOrDefault(InvoiceStatus.DRAFT.name(), 0L)
                + counts.getOrDefault(InvoiceStatus.SENT.name(), 0L));
        summary.setTotal(invoiceStore.countByOrgId(orgId));
        summary.setPaidAmount(invoiceStore.sumPaidAmount(orgId));
        return summary;
    }

    public void validateAndCalculate(InvoiceDto dto) {
        invoiceValidator.validate(dto);
    }

    public org.springframework.data.domain.Page<InvoiceDto> searchInvoices(String orgId, String status, String clientName,
                                                                          String clientId, String search, int page, int size) {
        if (orgId == null || orgId.isBlank()) {
            throw new com.moneyops.shared.exceptions.UnauthorizedException("Missing organization context");
        }
        Pageable pageable = PageRequest.of(page, size, Sort.by(Sort.Direction.DESC, "createdAt"));

        // Free-text search spans invoice number and client name, which are not both
        // available as queryable columns, so filter the org's invoices in memory and
        // paginate the filtered result consistently.
        if (search != null && !search.trim().isEmpty()) {
            return searchInvoicesByText(orgId, status, clientId, search.trim(), pageable);
        }

        if (status != null && !status.trim().isEmpty()) {
            InvoiceStatus targetStatus = InvoiceStatus.valueOf(status.toUpperCase());
            Page<Invoice> invoicePage = invoiceStore.findByOrgIdAndStatus(orgId, targetStatus, pageable);
            List<InvoiceDto> dtoList = populateClientDetails(invoicePage.getContent(), orgId);
            return new org.springframework.data.domain.PageImpl<>(dtoList, pageable, invoicePage.getTotalElements());
        }

        if (clientId != null && !clientId.trim().isEmpty()) {
            Page<Invoice> invoicePage = invoiceStore.findByOrgIdAndClientId(orgId, clientId, pageable);
            List<InvoiceDto> dtoList = populateClientDetails(invoicePage.getContent(), orgId);
            return new org.springframework.data.domain.PageImpl<>(dtoList, pageable, invoicePage.getTotalElements());
        }

        // For client name search, use existing fuzzy matching, then paginate the result.
        if (clientName != null && !clientName.trim().isEmpty()) {
            final String query = clientName.toLowerCase().trim();
            var clients = clientStore.findAllByOrgId(orgId);
            org.apache.commons.text.similarity.JaroWinklerSimilarity similarity = new org.apache.commons.text.similarity.JaroWinklerSimilarity();

            var matchedClientIds = clients.stream()
                .filter(c -> c.getName() != null && similarity.apply(query, c.getName().toLowerCase()) > 0.85)
                .map(com.moneyops.clients.entity.Client::getId)
                .collect(Collectors.toSet());

            List<Invoice> filtered = invoiceStore.findAllByOrgId(orgId).stream()
                .filter(inv -> inv.getClientId() != null && matchedClientIds.contains(inv.getClientId()))
                .sorted(createdAtDesc())
                .collect(Collectors.toList());
            return toPage(filtered, pageable, orgId);
        }

        return getAllInvoices(orgId, page, size);
    }

    private org.springframework.data.domain.Page<InvoiceDto> searchInvoicesByText(String orgId, String status,
                                                                                 String clientId, String search,
                                                                                 Pageable pageable) {
        final InvoiceStatus targetStatus = (status != null && !status.trim().isEmpty())
                ? InvoiceStatus.valueOf(status.toUpperCase())
                : null;
        final String trimmedClientId = (clientId != null && !clientId.trim().isEmpty()) ? clientId.trim() : null;
        final String needle = search.toLowerCase(Locale.ROOT);

        List<Invoice> filtered = invoiceStore.findAllByOrgId(orgId).stream()
                .filter(inv -> targetStatus == null || inv.getStatus() == targetStatus)
                .filter(inv -> trimmedClientId == null || trimmedClientId.equals(inv.getClientId()))
                .filter(inv -> containsIgnoreCase(inv.getInvoiceNumber(), needle)
                        || containsIgnoreCase(inv.getClientName(), needle))
                .sorted(createdAtDesc())
                .collect(Collectors.toList());

        return toPage(filtered, pageable, orgId);
    }

    private org.springframework.data.domain.Page<InvoiceDto> toPage(List<Invoice> invoices, Pageable pageable, String orgId) {
        long total = invoices.size();
        int start = (int) Math.min(pageable.getOffset(), total);
        int end = Math.min(start + pageable.getPageSize(), invoices.size());
        List<Invoice> pageContent = start >= invoices.size() ? List.of() : invoices.subList(start, end);
        List<InvoiceDto> dtoList = populateClientDetails(pageContent, orgId);
        return new org.springframework.data.domain.PageImpl<>(dtoList, pageable, total);
    }

    private Comparator<Invoice> createdAtDesc() {
        return Comparator.comparing(Invoice::getCreatedAt, Comparator.nullsLast(Comparator.reverseOrder()));
    }

    private boolean containsIgnoreCase(String value, String needle) {
        return value != null && value.toLowerCase(Locale.ROOT).contains(needle);
    }

    public InvoiceDto getInvoiceById(String id, String orgId) {
        Invoice invoice = invoiceStore.findByIdAndOrgId(id, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));
        return populateClientDetails(invoice);
    }

    public InvoiceDto createInvoice(InvoiceDto dto, String orgId, String userId) {
        if (orgId == null || orgId.isBlank()) throw new com.moneyops.shared.exceptions.UnauthorizedException("Missing organization context");

        if (userId == null || userId.isBlank()) {
            throw new com.moneyops.shared.exceptions.UnauthorizedException("Missing user context");
        }

        // Enforce protected create rules (membership + active status + PIN).
        var creator = teamActionAuthorizationService.assertUserCanCreateSensitiveAction(
                orgId,
                userId,
                dto.getTeamActionCode()
        );

        // Default source to MANUAL if caller didn't specify.
        if (dto.getSource() == null || dto.getSource().isBlank()) {
            dto.setSource("MANUAL");
        }

        // ✨ Idempotency check 
        if (dto.getIdempotencyKey() != null) {
            var existing = invoiceStore.findByOrgIdAndInvoiceNumber(orgId, dto.getInvoiceNumber());
            if (existing.isPresent()) return populateClientDetails(existing.get());
        }

        invoiceValidator.validate(dto);

        if (dto.getClientId() != null) {
            clientStore.findByIdAndOrgId(dto.getClientId(), orgId).ifPresentOrElse(client -> {
                // Lock in the snapshot data
                dto.setClientName(client.getName());
                dto.setClientEmail(client.getEmail());
                dto.setClientCompany(client.getCompany());
                dto.setClientPhone(client.getPhoneNumber());
            }, () -> {
                throw new ResponseStatusException(HttpStatus.NOT_FOUND, "Client not found.");
            });
        }

        Invoice invoice = invoiceMapper.toEntity(dto);
        invoice.setOrgId(orgId);
        invoice.setCreatedBy(creator.userId());
        invoice.setCreatedByEmail(creator.email());
        invoice.setCreatedByRole(creator.role());
        invoice.setSource(dto.getSource());
        
        // Auto-generate invoice number if not provided
        if (invoice.getInvoiceNumber() == null || invoice.getInvoiceNumber().trim().isEmpty()) {
            String dateStamp = java.time.format.DateTimeFormatter.ofPattern("yyyyMMdd").format(java.time.LocalDate.now());
            String randomStr = UUID.randomUUID().toString().substring(0, 4).toUpperCase();
            invoice.setInvoiceNumber("INV-" + dateStamp + "-" + randomStr);
        }

        invoice.setStatus(InvoiceStatus.DRAFT);
        invoice.setCreatedAt(LocalDateTime.now());
        invoice.setUpdatedAt(LocalDateTime.now());
        // Balance initialization
        invoice.setAmountPaid(BigDecimal.ZERO);
        invoice.setBalanceDue(BigDecimal.ZERO); // Will be updated by recalculateInvoiceTotals

        // Recalculate totals server-side (do not trust frontend)
        recalculateInvoiceTotals(invoice);

        Invoice saved = invoiceStore.save(invoice);
        auditLogService.logCreate("INVOICE", saved.getId(), saved);
        
        // Publish Kafka event
        publishInvoiceEvent(saved, "INVOICE_CREATED", "Invoice created via " + dto.getSource());
        
        return populateClientDetails(saved);
    }

    public InvoiceDto updateInvoice(String id, InvoiceDto dto, String orgId) {
        Invoice existing = invoiceStore.findByIdAndOrgId(id, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));

        if (existing.getStatus() != InvoiceStatus.DRAFT) {
            throw new IllegalStateException("Can only update draft invoices");
        }

        invoiceValidator.validate(dto);

        Invoice updated = invoiceMapper.toEntity(dto);
        updated.setId(id);
        updated.setOrgId(orgId);
        updated.setCreatedAt(existing.getCreatedAt());
        updated.setCreatedBy(existing.getCreatedBy());
        updated.setCreatedByEmail(existing.getCreatedByEmail());
        updated.setCreatedByRole(existing.getCreatedByRole());
        updated.setSource(existing.getSource());
        updated.setUpdatedAt(LocalDateTime.now());
        // Preserve any already-recorded payment unless the caller explicitly changes it.
        updated.setAmountPaid(existing.getAmountPaid() != null ? existing.getAmountPaid() : BigDecimal.ZERO);
        if (updated.getPaymentDate() == null) {
            updated.setPaymentDate(existing.getPaymentDate());
        }

        // Since items are embedded, simply saving the updated invoice includes its items
        recalculateInvoiceTotals(updated); // Recalculate totals after item changes

        // Setting status to PAID must record a complete payment, otherwise the
        // invoice would look paid while amountPaid/balanceDue stay inconsistent.
        if (updated.getStatus() == InvoiceStatus.PAID) {
            updated.setPaymentDate(dto.getPaymentDate() != null ? dto.getPaymentDate() : LocalDate.now());
            updated.setAmountPaid(updated.getTotalAmount() != null ? updated.getTotalAmount() : BigDecimal.ZERO);
            updated.setBalanceDue(BigDecimal.ZERO);
        }

        Invoice saved = invoiceStore.save(updated);
        return populateClientDetails(saved);
    }

    public void deleteInvoice(String id, String orgId) {
        Invoice invoice = invoiceStore.findByIdAndOrgId(id, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));

        if (invoice.getStatus() == InvoiceStatus.PAID) {
            throw new IllegalStateException("Cannot delete paid invoices");
        }

        // ✨ Soft Delete
        invoice.setStatus(InvoiceStatus.CANCELLED);
        invoice.setUpdatedAt(LocalDateTime.now());
        Invoice saved = invoiceStore.save(invoice);
        
        // Publish Kafka event
        publishInvoiceEvent(saved, "INVOICE_CANCELLED", "Invoice cancelled");
    }

    public InvoiceDto sendInvoice(String id, String orgId) {
        Invoice invoice = invoiceStore.findByIdAndOrgId(id, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));

        if (invoice.getClientEmail() == null || invoice.getClientEmail().isBlank()) {
            throw new ValidationException("Invoice recipient email is missing.");
        }

        InvoiceStatus currentStatus = invoice.getStatus();
        if (currentStatus == InvoiceStatus.PAID) {
            throw new ValidationException("Paid invoices cannot be sent.");
        }
        if (currentStatus == InvoiceStatus.OVERDUE) {
            throw new ValidationException("Overdue invoices cannot be sent until they are updated or resent through the allowed workflow.");
        }
        if (currentStatus != InvoiceStatus.DRAFT && currentStatus != InvoiceStatus.SENT) {
            throw new ValidationException("Only draft or sent invoices can be emailed.");
        }

        String orgName = getOrganizationDisplayName(orgId);
        String subject = buildInvoiceEmailSubject(invoice, orgName);
        String htmlContent = buildInvoiceEmailContent(invoice, orgName);

        if (queueConfig.isQueuesEnabled()) {
            java.util.Map<String, Object> payload = new java.util.HashMap<>();
            payload.put("toEmail", invoice.getClientEmail());
            payload.put("subject", subject);
            payload.put("htmlContent", htmlContent);
            payload.put("invoiceId", id);
            payload.put("orgId", orgId);
            queueService.pushJob(com.moneyops.queue.RedisQueueConfig.QUEUE_EMAIL, "INVOICE_EMAIL", payload);
            log.info("Invoice {} email job pushed to queue", id);
        } else {
            emailService.sendInvoiceEmail(invoice.getClientEmail(), subject, htmlContent);
        }

        Invoice beforeUpdate = invoiceMapper.toEntity(invoiceMapper.toDto(invoice));
        if (currentStatus == InvoiceStatus.DRAFT) {
            invoice.setStatus(InvoiceStatus.SENT);
        }
        invoice.setUpdatedAt(LocalDateTime.now());
        Invoice saved = invoiceStore.save(invoice);
        auditLogService.logUpdate("INVOICE", saved.getId(), beforeUpdate, saved);
        
        // Publish Kafka event
        publishInvoiceEvent(saved, "INVOICE_SENT", "Invoice sent to client");
        return populateClientDetails(saved);
    }

    public void sendFollowUpEmail(String id, String orgId) {
        Invoice invoice = invoiceStore.findByIdAndOrgId(id, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));

        if (invoice.getClientEmail() == null || invoice.getClientEmail().isBlank()) {
            throw new ValidationException("Invoice recipient email is missing.");
        }

        if (invoice.getStatus() == InvoiceStatus.PAID) {
            throw new ValidationException("Cannot send follow-up for a paid invoice.");
        }

        String orgName = getOrganizationDisplayName(orgId);
        String dueDate = invoice.getDueDate() != null
                ? invoice.getDueDate().format(DateTimeFormatter.ofPattern("dd MMM yyyy"))
                : "N/A";
        String amount = invoice.getTotalAmount() != null
                ? invoice.getTotalAmount().toPlainString()
                : "0.00";

        if (queueConfig.isQueuesEnabled()) {
            java.util.Map<String, Object> payload = new java.util.HashMap<>();
            payload.put("toEmail", invoice.getClientEmail());
            payload.put("invoiceNumber", invoice.getInvoiceNumber());
            payload.put("clientName", invoice.getClientName());
            payload.put("orgName", orgName);
            payload.put("dueDate", dueDate);
            payload.put("amount", amount);
            queueService.pushJob(com.moneyops.queue.RedisQueueConfig.QUEUE_EMAIL, "INVOICE_FOLLOWUP", payload);
            log.info("Invoice {} follow-up email job pushed to queue", id);
        } else {
            emailService.sendInvoiceFollowUp(
                    invoice.getClientEmail(),
                    invoice.getInvoiceNumber(),
                    invoice.getClientName(),
                    orgName,
                    dueDate,
                    amount
            );
        }

        auditLogService.logUpdate("INVOICE", invoice.getId(),
                invoiceMapper.toEntity(invoiceMapper.toDto(invoice)), invoice);
    }

    public InvoiceDto markPaid(String id, String orgId) {
        Invoice invoice = invoiceStore.findByIdAndOrgId(id, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));

        if (invoice.getStatus() != InvoiceStatus.SENT) {
            throw new IllegalStateException("Can only mark sent invoices as paid");
        }

        invoice.setStatus(InvoiceStatus.PAID);
        invoice.setPaymentDate(LocalDate.now());
        invoice.setAmountPaid(invoice.getTotalAmount());
        invoice.setBalanceDue(BigDecimal.ZERO);
        invoice.setUpdatedAt(LocalDateTime.now());
        Invoice saved = invoiceStore.save(invoice);
        
        // Publish Kafka events
        publishInvoiceEvent(saved, "INVOICE_PAID", "Invoice marked as paid");
        publishPaymentEvent(saved, "PAYMENT_RECEIVED", "Payment received for invoice");
        
        return populateClientDetails(saved);
    }

    public byte[] generateInvoicePdf(String id, String orgId) {
        if (queueConfig.isQueuesEnabled()) {
            java.util.Map<String, Object> payload = new java.util.HashMap<>();
            payload.put("invoiceId", id);
            payload.put("orgId", orgId);
            queueService.pushJob(com.moneyops.queue.RedisQueueConfig.QUEUE_PDF, "INVOICE_PDF", payload);
            log.info("Invoice {} PDF generation job pushed to queue", id);
            return new byte[0];
        }

        Invoice invoice = invoiceStore.findByIdAndOrgId(id, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));

        String orgName = getOrganizationDisplayName(orgId);
        try (ByteArrayOutputStream outputStream = new ByteArrayOutputStream()) {
            Document document = new Document(PageSize.A4, 36, 36, 36, 36);
            PdfWriter.getInstance(document, outputStream);
            document.open();

            addTitle(document, "Invoice " + invoice.getInvoiceNumber());
            addText(document, orgName, 14, true);
            addSpacer(document, 8);

            PdfPTable summaryTable = new PdfPTable(2);
            summaryTable.setWidthPercentage(100);
            summaryTable.setSpacingAfter(16);
            summaryTable.setWidths(new float[]{1f, 1f});
            summaryTable.getDefaultCell().setBorder(PdfPCell.NO_BORDER);
            summaryTable.addCell(buildBorderlessCell("Client", true));
            summaryTable.addCell(buildBorderlessCell("Invoice Details", true));
            summaryTable.addCell(buildBorderlessCell(safe(invoice.getClientName()), false));
            summaryTable.addCell(buildBorderlessCell(
                    "Issue Date: " + formatDate(invoice.getIssueDate()) + "\n" +
                    "Due Date: " + formatDate(invoice.getDueDate()) + "\n" +
                    "Status: " + invoice.getStatus().name(),
                    false
            ));
            if (invoice.getClientEmail() != null && !invoice.getClientEmail().isBlank()) {
                summaryTable.addCell(buildBorderlessCell(invoice.getClientEmail(), false));
            } else {
                summaryTable.addCell(buildBorderlessCell("No client email", false));
            }
            summaryTable.addCell(buildBorderlessCell("Currency: " + safe(invoice.getCurrency()), false));
            document.add(summaryTable);

            PdfPTable itemsTable = new PdfPTable(4);
            itemsTable.setWidthPercentage(100);
            itemsTable.setWidths(new float[]{4f, 1f, 2f, 2f});
            itemsTable.setSpacingAfter(16);
            itemsTable.addCell(buildHeaderCell("Description"));
            itemsTable.addCell(buildHeaderCell("Qty"));
            itemsTable.addCell(buildHeaderCell("Rate"));
            itemsTable.addCell(buildHeaderCell("Amount"));

            if (invoice.getItems() != null && !invoice.getItems().isEmpty()) {
                for (InvoiceItem item : invoice.getItems()) {
                    itemsTable.addCell(buildBodyCell(safe(item.getDescription())));
                    itemsTable.addCell(buildBodyCell(String.valueOf(item.getQuantity())));
                    itemsTable.addCell(buildBodyCell(formatMoney(item.getRate())));
                    itemsTable.addCell(buildBodyCell(formatMoney(item.getLineTotal())));
                }
            } else {
                PdfPCell emptyCell = buildBodyCell("No line items");
                emptyCell.setColspan(4);
                emptyCell.setHorizontalAlignment(Element.ALIGN_CENTER);
                itemsTable.addCell(emptyCell);
            }
            document.add(itemsTable);

            PdfPTable totalsTable = new PdfPTable(2);
            totalsTable.setHorizontalAlignment(Element.ALIGN_RIGHT);
            totalsTable.setWidthPercentage(45);
            totalsTable.setWidths(new float[]{1.5f, 1f});
            totalsTable.addCell(buildBorderlessCell("Subtotal", true));
            totalsTable.addCell(buildBorderlessCell(formatMoney(invoice.getSubtotal()), false));
            totalsTable.addCell(buildBorderlessCell("GST", true));
            totalsTable.addCell(buildBorderlessCell(formatMoney(invoice.getGstTotal()), false));
            totalsTable.addCell(buildBorderlessCell("Total", true));
            totalsTable.addCell(buildBorderlessCell(formatMoney(invoice.getTotalAmount()), true));
            document.add(totalsTable);

            if (invoice.getNotes() != null && !invoice.getNotes().isBlank()) {
                addSpacer(document, 16);
                addText(document, "Notes", 12, true);
                addText(document, invoice.getNotes(), 11, false);
            }

            if (invoice.getTermsAndConditions() != null && !invoice.getTermsAndConditions().isBlank()) {
                addSpacer(document, 12);
                addText(document, "Terms and Conditions", 12, true);
                addText(document, invoice.getTermsAndConditions(), 11, false);
            }

            document.close();
            return outputStream.toByteArray();
        } catch (DocumentException | java.io.IOException ex) {
            throw new com.moneyops.shared.exceptions.BusinessRuleException("Failed to generate invoice PDF", ex);
        }
    }

    public List<InvoiceDto> getOverdueInvoices(String orgId) {
        List<Invoice> overdue = invoiceStore.findOverdueByOrgId(orgId, LocalDate.now());
        for (Invoice invoice : overdue) {
            invoice.setStatus(InvoiceStatus.OVERDUE);
        }
        return populateClientDetails(overdue, orgId);
    }

    // InvoiceItem operations
    public InvoiceItemDto addItem(String invoiceId, InvoiceItemDto itemDto, String orgId) {
        Invoice invoice = invoiceStore.findByIdAndOrgId(invoiceId, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));

        if (invoice.getStatus() != InvoiceStatus.DRAFT) {
            throw new IllegalStateException("Can only add items to draft invoices");
        }

        InvoiceItem item = new InvoiceItem();
        item.setType(InvoiceItem.ItemType.valueOf(itemDto.getType()));
        item.setDescription(itemDto.getDescription());
        item.setQuantity(itemDto.getQuantity());
        item.setRate(itemDto.getRate());
        item.setGstPercent(itemDto.getGstPercent());

        // Calculate line amounts
        var qty = item.getType() == InvoiceItem.ItemType.SERVICE ? 1 : item.getQuantity();
        var lineSubtotal = item.getRate().multiply(BigDecimal.valueOf(qty));
        var lineGst = lineSubtotal.multiply(item.getGstPercent().divide(BigDecimal.valueOf(100)));
        var lineTotal = lineSubtotal.add(lineGst);

        item.setLineSubtotal(lineSubtotal);
        item.setLineGst(lineGst);
        item.setLineTotal(lineTotal);

        if (invoice.getItems() == null) {
            invoice.setItems(new java.util.ArrayList<>());
        }
        invoice.getItems().add(item);

        // Recalculate invoice totals
        recalculateInvoiceTotals(invoice);

        invoiceStore.save(invoice);
        return invoiceMapper.toItemDto(item);
    }

    public void updateItem(String itemId, InvoiceItemDto itemDto, String orgId) {
        // Need to find which invoice contains this item
        // In MongoDB we usually know the invoice ID, but if only itemId is provided:
        Invoice invoice = invoiceStore.findAllByOrgId(orgId).stream()
                .filter(inv -> inv.getItems() != null && inv.getItems().stream().anyMatch(i -> i.getId().equals(itemId)))
                .findFirst()
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Item not found in any invoice for this org"));

        if (invoice.getStatus() != InvoiceStatus.DRAFT) {
            throw new IllegalStateException("Can only update items in draft invoices");
        }

        InvoiceItem item = invoice.getItems().stream()
                .filter(i -> i.getId().equals(itemId))
                .findFirst()
                .get();

        item.setDescription(itemDto.getDescription());
        item.setQuantity(itemDto.getQuantity());
        item.setRate(itemDto.getRate());
        item.setGstPercent(itemDto.getGstPercent());

        var qty = item.getType() == InvoiceItem.ItemType.SERVICE ? 1 : item.getQuantity();
        var lineSubtotal = item.getRate().multiply(BigDecimal.valueOf(qty));
        var lineGst = lineSubtotal.multiply(item.getGstPercent().divide(BigDecimal.valueOf(100)));
        var lineTotal = lineSubtotal.add(lineGst);

        item.setLineSubtotal(lineSubtotal);
        item.setLineGst(lineGst);
        item.setLineTotal(lineTotal);

        // Recalculate invoice totals
        recalculateInvoiceTotals(invoice);
        invoiceStore.save(invoice);
    }

    public void deleteItem(String itemId, String orgId) {
        Invoice invoice = invoiceStore.findAllByOrgId(orgId).stream()
                .filter(inv -> inv.getItems() != null && inv.getItems().stream().anyMatch(i -> i.getId().equals(itemId)))
                .findFirst()
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Item not found in any invoice for this org"));

        if (invoice.getStatus() != InvoiceStatus.DRAFT) {
            throw new IllegalStateException("Can only delete items from draft invoices");
        }

        invoice.getItems().removeIf(i -> i.getId().equals(itemId));

        // Recalculate invoice totals
        recalculateInvoiceTotals(invoice);
        invoiceStore.save(invoice);
    }

    private void recalculateInvoiceTotals(Invoice invoice) {
        BigDecimal subtotal = BigDecimal.ZERO;
        BigDecimal gstTotal = BigDecimal.ZERO;
        BigDecimal totalAmount = BigDecimal.ZERO;

        if (invoice.getItems() != null) {
            for (InvoiceItem item : invoice.getItems()) {
                subtotal = subtotal.add(item.getLineSubtotal());
                gstTotal = gstTotal.add(item.getLineGst());
                totalAmount = totalAmount.add(item.getLineTotal());
            }
        }

        invoice.setSubtotal(subtotal);
        invoice.setGstTotal(gstTotal);
        invoice.setTotalAmount(totalAmount);
        
        // Update balance due
        BigDecimal paid = invoice.getAmountPaid() != null ? invoice.getAmountPaid() : BigDecimal.ZERO;
        invoice.setBalanceDue(totalAmount.subtract(paid));
        invoice.setUpdatedAt(LocalDateTime.now());
    }





    private InvoiceDto populateClientDetails(Invoice invoice) {
        InvoiceDto dto = invoiceMapper.toDto(invoice);
        
        // If snapshot exists, it's already in the DTO from mapping.
        // We only fallback to lookup if snapshot is missing (for legacy data).
        if (dto.getClientName() == null && invoice.getClientId() != null) {
            clientStore.findByIdAndOrgId(invoice.getClientId(), invoice.getOrgId())
                    .ifPresentOrElse(client -> {
                        dto.setClientName(client.getName());
                        dto.setClientEmail(client.getEmail());
                        dto.setClientCompany(client.getCompany());
                        dto.setClientPhone(client.getPhoneNumber());
                    }, () -> {
                        dto.setClientName("Unknown Client (Orphan)");
                    });
        }
        return dto;
    }

    private List<InvoiceDto> populateClientDetails(List<Invoice> invoices, String orgId) {
        if (invoices == null || invoices.isEmpty()) {
            return List.of();
        }
        boolean needsLookup = invoices.stream()
                .anyMatch(inv -> (inv.getClientName() == null || inv.getClientName().isBlank()) && inv.getClientId() != null);
        Map<String, com.moneyops.clients.entity.Client> clientMap = needsLookup
                ? clientStore.findAllByOrgId(orgId).stream()
                        .filter(c -> c.getId() != null)
                        .collect(Collectors.toMap(com.moneyops.clients.entity.Client::getId, c -> c, (a, b) -> a))
                : Map.of();

        return invoices.stream().map(invoice -> {
            InvoiceDto dto = invoiceMapper.toDto(invoice);
            if (dto.getClientName() == null && invoice.getClientId() != null) {
                com.moneyops.clients.entity.Client client = clientMap.get(invoice.getClientId());
                if (client != null) {
                    dto.setClientName(client.getName());
                    dto.setClientEmail(client.getEmail());
                    dto.setClientCompany(client.getCompany());
                    dto.setClientPhone(client.getPhoneNumber());
                } else {
                    dto.setClientName("Unknown Client (Orphan)");
                }
            }
            return dto;
        }).collect(Collectors.toList());
    }

    private String getOrganizationDisplayName(String orgId) {
        return orgStore.findById(orgId)
                .map(org -> {
                    if (org.getTradingName() != null && !org.getTradingName().isBlank()) {
                        return org.getTradingName();
                    }
                    if (org.getLegalName() != null && !org.getLegalName().isBlank()) {
                        return org.getLegalName();
                    }
                    return "MoneyOps";
                })
                .orElse("MoneyOps");
    }

    private String buildInvoiceEmailSubject(Invoice invoice, String orgName) {
        return "Invoice " + invoice.getInvoiceNumber() + " from " + orgName;
    }

    private String buildInvoiceEmailContent(Invoice invoice, String orgName) {
        String issueDate = invoice.getIssueDate() != null
                ? invoice.getIssueDate().format(DateTimeFormatter.ofPattern("dd MMM yyyy"))
                : "N/A";
        String dueDate = invoice.getDueDate() != null
                ? invoice.getDueDate().format(DateTimeFormatter.ofPattern("dd MMM yyyy"))
                : "N/A";
        String clientName = invoice.getClientName() != null && !invoice.getClientName().isBlank()
                ? invoice.getClientName()
                : "Customer";

        String itemsHtml = "";
        if (invoice.getItems() != null && !invoice.getItems().isEmpty()) {
            itemsHtml = invoice.getItems().stream()
                    .map(item -> "<tr>" +
                            "<td style='padding: 8px 0; color: #333;'>" + safe(item.getDescription()) + "</td>" +
                            "<td style='padding: 8px 0; color: #666; text-align: right;'>" + item.getQuantity() + "</td>" +
                            "<td style='padding: 8px 0; color: #666; text-align: right;'>INR " + item.getRate() + "</td>" +
                            "<td style='padding: 8px 0; color: #111; text-align: right; font-weight: 600;'>INR " + item.getLineTotal() + "</td>" +
                            "</tr>")
                    .collect(Collectors.joining());
            itemsHtml = "<table style='width: 100%; border-collapse: collapse; margin-top: 16px;'>" +
                    "<thead><tr>" +
                    "<th style='text-align: left; padding-bottom: 8px; color: #666; border-bottom: 1px solid #eee;'>Item</th>" +
                    "<th style='text-align: right; padding-bottom: 8px; color: #666; border-bottom: 1px solid #eee;'>Qty</th>" +
                    "<th style='text-align: right; padding-bottom: 8px; color: #666; border-bottom: 1px solid #eee;'>Rate</th>" +
                    "<th style='text-align: right; padding-bottom: 8px; color: #666; border-bottom: 1px solid #eee;'>Amount</th>" +
                    "</tr></thead><tbody>" + itemsHtml + "</tbody></table>";
        }

        return "<div style='font-family: Arial, sans-serif; max-width: 640px; margin: 0 auto; padding: 24px; border: 1px solid #eee; border-radius: 12px;'>" +
                "<h2 style='color: #111; margin-top: 0;'>Invoice " + safe(invoice.getInvoiceNumber()) + "</h2>" +
                "<p style='color: #444;'>Hello " + safe(clientName) + ",</p>" +
                "<p style='color: #444;'>Please find your invoice details below from <strong>" + safe(orgName) + "</strong>.</p>" +
                "<div style='background: #f8f8f8; border-radius: 10px; padding: 16px; margin: 20px 0;'>" +
                "<p style='margin: 0 0 8px; color: #666;'>Issue Date: <strong style='color: #111;'>" + issueDate + "</strong></p>" +
                "<p style='margin: 0 0 8px; color: #666;'>Due Date: <strong style='color: #111;'>" + dueDate + "</strong></p>" +
                "<p style='margin: 0; color: #666;'>Total Amount: <strong style='color: #111;'>INR " + invoice.getTotalAmount() + "</strong></p>" +
                "</div>" +
                itemsHtml +
                "<p style='margin-top: 20px; color: #444;'>If you have any questions, please reply to this email.</p>" +
                "<p style='margin-top: 24px; color: #777; font-size: 12px;'>Sent via MoneyOps</p>" +
                "</div>";
    }

    private String safe(String value) {
        return value == null ? "" : value;
    }

    private String formatDate(LocalDate date) {
        return date == null ? "N/A" : date.format(DateTimeFormatter.ofPattern("dd MMM yyyy"));
    }

    private String formatMoney(BigDecimal amount) {
        return "INR " + (amount == null ? BigDecimal.ZERO : amount);
    }

    private void addTitle(Document document, String text) throws DocumentException {
        var title = new Paragraph(text, FontFactory.getFont(FontFactory.HELVETICA_BOLD, 20));
        title.setSpacingAfter(8);
        document.add(title);
    }

    private void addText(Document document, String text, float size, boolean bold) throws DocumentException {
        var fontName = bold ? FontFactory.HELVETICA_BOLD : FontFactory.HELVETICA;
        var paragraph = new Paragraph(text, FontFactory.getFont(fontName, size));
        paragraph.setSpacingAfter(4);
        document.add(paragraph);
    }

    private void addSpacer(Document document, float spacing) throws DocumentException {
        Paragraph spacer = new Paragraph(" ");
        spacer.setSpacingAfter(spacing);
        document.add(spacer);
    }

    private PdfPCell buildHeaderCell(String text) {
        PdfPCell cell = new PdfPCell(new Phrase(text, FontFactory.getFont(FontFactory.HELVETICA_BOLD, 11)));
        cell.setPadding(8);
        return cell;
    }

    private PdfPCell buildBodyCell(String text) {
        PdfPCell cell = new PdfPCell(new Phrase(text, FontFactory.getFont(FontFactory.HELVETICA, 10)));
        cell.setPadding(8);
        return cell;
    }

    private PdfPCell buildBorderlessCell(String text, boolean bold) {
        var fontName = bold ? FontFactory.HELVETICA_BOLD : FontFactory.HELVETICA;
        PdfPCell cell = new PdfPCell(new Phrase(text, FontFactory.getFont(fontName, 11)));
        cell.setBorder(PdfPCell.NO_BORDER);
        cell.setPadding(4);
        return cell;
    }

    public List<com.moneyops.audit.entity.AuditLog> getInvoiceLogs(String id, String orgId) {
        // First verify ownership
        getInvoiceById(id, orgId);
        return auditLogService.getAuditLogsByEntityId(id);
    }

    public List<com.moneyops.transactions.dto.TransactionDto> getInvoicePayments(String id, String orgId) {
        // First verify ownership
        getInvoiceById(id, orgId);
        return transactionService.getTransactionsByInvoice(id, orgId);
    }

    public com.moneyops.transactions.dto.TransactionDto recordPayment(String id, com.moneyops.transactions.dto.TransactionDto paymentDto, String orgId, String userId) {
        Invoice invoice = invoiceStore.findByIdAndOrgId(id, orgId)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "Invoice not found"));


        paymentDto.setInvoiceId(id);
        paymentDto.setClientId(invoice.getClientId());
        paymentDto.setType("INCOME");
        if (paymentDto.getCurrency() == null) paymentDto.setCurrency(invoice.getCurrency());
        
        // Ensure transaction date is present for validation
        if (paymentDto.getTransactionDate() == null) {
            paymentDto.setTransactionDate(LocalDate.now());
        }

        // ✨ We don't call transactionService here if we want to avoid double-processing, 
        // but transactionService is where the DB write happens.
        com.moneyops.transactions.dto.TransactionDto createdTransaction = transactionService.createTransaction(paymentDto, orgId, userId);

        // ✨ Denormalized sync
        BigDecimal paid = invoice.getAmountPaid() != null ? invoice.getAmountPaid() : BigDecimal.ZERO;
        BigDecimal incoming = paymentDto.getAmount() != null ? paymentDto.getAmount() : BigDecimal.ZERO;
        BigDecimal totalAmount = invoice.getTotalAmount() != null ? invoice.getTotalAmount() : BigDecimal.ZERO;
        BigDecimal nextPaid = paid.add(incoming);
        if (nextPaid.compareTo(totalAmount) > 0) {
            nextPaid = totalAmount;
        }

        invoice.setAmountPaid(nextPaid);
        invoice.setBalanceDue(totalAmount.subtract(nextPaid).max(BigDecimal.ZERO));
        
        if (invoice.getBalanceDue().compareTo(BigDecimal.ZERO) <= 0) {
            invoice.setStatus(InvoiceStatus.PAID);
            invoice.setPaymentDate(paymentDto.getTransactionDate());
        } else if (invoice.getStatus() == InvoiceStatus.DRAFT) {
            invoice.setStatus(InvoiceStatus.SENT); // Transition out of draft if payment received
        }

        invoice.setUpdatedAt(LocalDateTime.now());
        invoiceStore.save(invoice);

return createdTransaction;
    }

    // ===== Kafka Event Publishing =====

    /**
     * Publish invoice event to transactional outbox.
     * Event will be published to Kafka asynchronously by OutboxPublisherWorker.
     * This method writes to the outbox within the current transaction, ensuring atomicity.
     */
    private void publishInvoiceEvent(Invoice invoice, String eventType, String message) {
        try {
            Map<String, Object> payload = new HashMap<>();
            payload.put("invoiceId", invoice.getId());
            payload.put("invoiceNumber", invoice.getInvoiceNumber());
            payload.put("clientId", invoice.getClientId());
            payload.put("orgId", invoice.getOrgId());
            payload.put("amount", invoice.getTotalAmount());
            payload.put("status", invoice.getStatus().name());
            payload.put("eventType", eventType);
            payload.put("message", message);
            payload.put("timestamp", LocalDateTime.now().toString());
            
            outboxService.writeEvent(
                "INVOICE",
                UUID.fromString(invoice.getId()),
                eventType,
                payload,
                UUID.fromString(invoice.getOrgId())
            );
            log.debug("Written invoice event to outbox: {}", eventType);
        } catch (Exception e) {
            log.error("Failed to write invoice event to outbox: {}", e.getMessage(), e);
            // Re-throw to rollback the entire transaction if outbox write fails
            throw new RuntimeException("Failed to write event to outbox", e);
        }
    }

    /**
     * Publish payment event to transactional outbox.
     */
    private void publishPaymentEvent(Invoice invoice, String eventType, String message) {
        try {
            Map<String, Object> payload = new HashMap<>();
            payload.put("invoiceId", invoice.getId());
            payload.put("invoiceNumber", invoice.getInvoiceNumber());
            payload.put("clientId", invoice.getClientId());
            payload.put("orgId", invoice.getOrgId());
            payload.put("amount", invoice.getTotalAmount());
            payload.put("eventType", eventType);
            payload.put("message", message);
            payload.put("timestamp", LocalDateTime.now().toString());
            
            outboxService.writeEvent(
                "PAYMENT",
                UUID.fromString(invoice.getId()),
                eventType,
                payload,
                UUID.fromString(invoice.getOrgId())
            );
            log.debug("Written payment event to outbox: {}", eventType);
        } catch (Exception e) {
            log.error("Failed to write payment event to outbox: {}", e.getMessage(), e);
            throw new RuntimeException("Failed to write event to outbox", e);
        }
    }

    private void publishClientEvent(String clientId, String orgId, String eventType, String message, Object clientData) {
        try {
            Map<String, Object> payload = new HashMap<>();
            payload.put("clientId", clientId);
            payload.put("orgId", orgId);
            payload.put("eventType", eventType);
            payload.put("message", message);
            payload.put("data", clientData);
            payload.put("timestamp", LocalDateTime.now().toString());
            
            // Use transactional outbox pattern for reliable event delivery
            outboxService.writeEvent(
                "CLIENT",
                UUID.fromString(clientId),
                eventType,
                payload,
                UUID.fromString(orgId)
            );
            log.debug("Written client event to outbox: {}", eventType);
        } catch (Exception e) {
            log.error("Failed to write client event to outbox: {}", e.getMessage(), e);
            throw new RuntimeException("Failed to write event to outbox", e);
        }
    }

    // Helper method to call from createInvoice
    private void publishInvoiceCreatedEvent(Invoice invoice) {
        publishInvoiceEvent(invoice, "INVOICE_CREATED", "New invoice created");
    }
}
