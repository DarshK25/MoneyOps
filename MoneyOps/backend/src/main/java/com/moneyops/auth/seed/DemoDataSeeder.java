package com.moneyops.auth.seed;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.moneyops.clients.entity.Client;
import com.moneyops.invoices.entity.Invoice;
import com.moneyops.invoices.entity.InvoiceItem;
import com.moneyops.invoices.entity.InvoiceStatus;
import com.moneyops.jpa.entity.OrganizationEntity;
import com.moneyops.jpa.entity.UserEntity;
import com.moneyops.jpa.persistence.ClientDocumentStore;
import com.moneyops.jpa.persistence.InvoiceDocumentStore;
import com.moneyops.jpa.persistence.TransactionDocumentStore;
import com.moneyops.jpa.repository.OrganizationJpaRepository;
import com.moneyops.jpa.repository.UserJpaRepository;
import com.moneyops.transactions.entity.Transaction;
import com.moneyops.transactions.entity.TransactionType;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

/**
 * Seeds a rich, deterministic demo workspace for recruiters and first-time visitors.
 * Idempotent: safe to run on every boot and via /api/auth/demo-login.
 */
@Component
@RequiredArgsConstructor
@Slf4j
public class DemoDataSeeder implements ApplicationRunner {

    public static final String DEMO_EMAIL = "demo@moneyops.in";
    public static final String LEGACY_DEMO_EMAIL = "recruiter@moneyops.in";
    public static final String DEMO_PASSWORD = "MoneyOps@2026";
    public static final String DEMO_USER_ID = "00000000-0000-4000-8000-000000000101";
    public static final String DEMO_ORG_ID = "00000000-0000-4000-8000-000000000201";
    public static final String DEMO_PIN = "1234";

    private final UserJpaRepository userJpaRepository;
    private final OrganizationJpaRepository orgJpaRepository;
    private final ClientDocumentStore clientStore;
    private final InvoiceDocumentStore invoiceStore;
    private final TransactionDocumentStore transactionStore;
    private final PasswordEncoder passwordEncoder;
    private final ObjectMapper objectMapper;

    @Override
    public void run(ApplicationArguments args) {
        try {
            ensureDemoAccountSeeded();
        } catch (Exception e) {
            log.warn("DemoDataSeeder skipped on startup: {}", e.getMessage());
        }
    }

    @Transactional
    public UserEntity ensureDemoAccountSeeded() {
        Optional<UserEntity> existingUserOpt = userJpaRepository.findByEmailAndDeletedAtIsNull(DEMO_EMAIL)
                .or(() -> userJpaRepository.findById(DEMO_USER_ID).filter(u -> u.getDeletedAt() == null))
                .or(() -> userJpaRepository.findByEmailAndDeletedAtIsNull(LEGACY_DEMO_EMAIL));
        UserEntity user = existingUserOpt.orElseGet(this::createDemoUser);
        if (!DEMO_EMAIL.equalsIgnoreCase(user.getEmail())) {
            user.setEmail(DEMO_EMAIL);
            user.setUpdatedAt(LocalDateTime.now());
            user = userJpaRepository.save(user);
        }

        String orgId = user.getOrgId() != null ? user.getOrgId() : DEMO_ORG_ID;
        final String demoUserId = user.getId();
        OrganizationEntity org = orgJpaRepository.findById(orgId)
                .filter(o -> o.getDeletedAt() == null)
                .orElseGet(() -> createDemoOrganization(orgId, demoUserId));

        if (!org.getId().equals(user.getOrgId()) || !Boolean.TRUE.equals(user.getOnboardingComplete())) {
            user.setOrgId(org.getId());
            user.setOnboardingComplete(true);
            user.setRole("OWNER");
            user.setStatus("ACTIVE");
            user = userJpaRepository.save(user);
        }

        if (invoiceStore.countByOrgId(org.getId()) == 0) {
            seedWorkspaceRecords(org.getId(), user.getId());
        }

        return user;
    }

    private UserEntity createDemoUser() {
        UserEntity user = new UserEntity();
        user.setId(DEMO_USER_ID);
        user.setEmail(DEMO_EMAIL);
        user.setName("Arjun Mehta (Demo)");
        user.setOrgId(DEMO_ORG_ID);
        user.setRole("OWNER");
        user.setStatus("ACTIVE");
        user.setPhone("+91 98204 55120");
        user.setOnboardingComplete(true);
        user.setPasswordHash(passwordEncoder.encode(DEMO_PASSWORD));
        user.setCreatedBy("demo_seeder");
        user.setUpdatedBy("demo_seeder");
        user.setCreatedAt(LocalDateTime.now());
        user.setUpdatedAt(LocalDateTime.now());
        return userJpaRepository.save(user);
    }

    private OrganizationEntity createDemoOrganization(String orgId, String userId) {
        String demoGstin = "27AABCV4821M1Z8";
        if (orgJpaRepository.findByGstin(demoGstin).isPresent()) {
            demoGstin = "27AABCV4821M9Z2";
        }

        OrganizationEntity org = new OrganizationEntity();
        org.setId(orgId);
        org.setName("VoltNest Energy Solutions Pvt. Ltd.");
        org.setLegalName("VoltNest Energy Solutions Pvt. Ltd.");
        org.setTradingName("VoltNest EV Charging");
        org.setBusinessType("private_limited");
        org.setIndustry("energy_utilities");
        org.setPrimaryEmail("finance@voltnestenergy.in");
        org.setPrimaryPhone("+91 20 6721 4400");
        org.setWebsite("https://voltnestenergy.in");
        org.setRegisteredAddress("Unit 402, Baner Biz Park, Baner Road, Pune, Maharashtra");
        org.setPincode("411045");
        org.setRegistrationDate(LocalDate.now().minusYears(3));
        org.setEmployeeCount(24);
        org.setAnnualTurnover("1Cr - 5Cr");
        org.setPanNumber("AABCV4821M");
        org.setStateOfRegistration("Maharashtra");
        org.setGstRegistered(true);
        org.setGstin(demoGstin);
        org.setGstFilingFrequency("MONTHLY");
        org.setVerificationTier("VERIFIED");
        String pinHash = passwordEncoder.encode(DEMO_PIN);
        org.setTeamActionCodeHash(pinHash);
        org.setCreatedBy(userId);
        org.setUpdatedBy(userId);
        org.setCreatedAt(LocalDateTime.now());
        org.setUpdatedAt(LocalDateTime.now());

        Map<String, Object> settings = new HashMap<>();
        settings.put("primaryActivity", "Design, supply, installation, and annual maintenance contracts (AMC) for commercial AC/DC EV charging stations across real-estate portfolios, logistics fleets, and hospitality campuses.");
        settings.put("targetMarket", "B2B");
        settings.put("keyProducts", List.of(
                "DC Fast Chargers (60kW-120kW)",
                "AC Smart Wallboxes (22kW)",
                "Charger AMC & Uptime SLA",
                "EV Fleet Readiness Audits"
        ));
        settings.put("currentChallenges", List.of(
                "Cash Flow Management",
                "Client Acquisition",
                "Tax Compliance"
        ));
        settings.put("accountingMethod", "accrual");
        settings.put("fyStartMonth", 4);
        settings.put("preferredLanguage", "en");
        settings.put("teamActionCodeHash", pinHash);

        try {
            org.setSettings(objectMapper.writeValueAsString(settings));
        } catch (Exception e) {
            org.setSettings("{}");
        }

        return orgJpaRepository.save(org);
    }

    private void seedWorkspaceRecords(String orgId, String userId) {
        LocalDate today = LocalDate.now();
        List<Client> existingClients = clientStore.findAllByOrgId(orgId);
        Map<String, Client> clientsByName = new HashMap<>();

        if (existingClients.isEmpty()) {
            List<Client> specs = List.of(
                    buildClient(orgId, userId, "Kalyani Tech Park Infra Ltd.", "billing@kalyanitechpark.in", "+91 98220 11402", "Kalyani Tech Park", "27AAACK4412L1Z4", "Pune", "Maharashtra", 30),
                    buildClient(orgId, userId, "Sahyadri Logistics & EV Fleet Pvt. Ltd.", "accounts@sahyadrifleet.in", "+91 98192 33011", "Sahyadri Fleet", "27AABCS9921H1Z1", "Navi Mumbai", "Maharashtra", 30),
                    buildClient(orgId, userId, "Deccan Hospitality Group", "ap@deccanhospitality.com", "+91 98450 88219", "Deccan Hotels", "29AABCD7811K1Z9", "Bengaluru", "Karnataka", 15),
                    buildClient(orgId, userId, "MetroSquare Commercial Estates", "finance@metrosquare.in", "+91 98211 77430", "MetroSquare REIT", "27AABCM5502Q1Z3", "Mumbai", "Maharashtra", 30),
                    buildClient(orgId, userId, "GreenMile Mobility Solutions", "payables@greenmileev.in", "+91 98114 66208", "GreenMile EV", "07AABCG3309R1Z6", "Gurugram", "Haryana", 30),
                    buildClient(orgId, userId, "Indus Industrial Parks LLP", "procurement@indusparks.in", "+91 98250 44190", "Indus Parks", "24AABCI8831M1Z2", "Ahmedabad", "Gujarat", 45)
            );
            for (Client c : specs) {
                Client saved = clientStore.save(c);
                clientsByName.put(saved.getName(), saved);
            }
        } else {
            for (Client c : existingClients) {
                clientsByName.put(c.getName(), c);
            }
        }

        if (invoiceStore.findAllByOrgId(orgId).isEmpty()) {
            seedInvoices(orgId, userId, today, clientsByName);
        }

        if (transactionStore.findAllByOrgId(orgId).isEmpty()) {
            seedTransactions(orgId, userId, today);
        }

        log.info("Seeded VoltNest demo workspace for orgId={}", orgId);
    }

    private Client buildClient(String orgId, String userId, String name, String email, String phone,
                               String company, String gstin, String city, String state, int terms) {
        Client c = new Client();
        c.setId(UUID.randomUUID().toString());
        c.setOrgId(orgId);
        c.setName(name);
        c.setEmail(email);
        c.setPhoneNumber(phone);
        c.setCompany(company);
        c.setGstin(gstin);
        c.setPaymentTerms(terms);
        c.setCurrency("INR");
        c.setStatus(Client.Status.ACTIVE);
        c.setSource("DEMO_SEED");
        c.setCreatedBy(userId);
        c.setUpdatedBy(userId);
        Client.Address addr = new Client.Address();
        addr.setCity(city);
        addr.setState(state);
        addr.setCountry("India");
        c.setBillingAddress(addr);
        return c;
    }

    private void seedInvoices(String orgId, String userId, LocalDate today, Map<String, Client> clients) {
        // Previous quarter & earlier paid invoices + GreenMile decline signal + Kalyani growth signal
        List<Invoice> batch = new ArrayList<>();
        LocalDate prevQuarterMid = today.minusMonths(3).withDayOfMonth(15);
        LocalDate prevQuarterLate = today.minusMonths(2).withDayOfMonth(18);
        LocalDate currQuarterEarly = today.minusDays(48);
        LocalDate currQuarterMid = today.minusDays(25);

        batch.add(makeInvoice(orgId, userId, "VN-2026-001", clients.get("Kalyani Tech Park Infra Ltd."),
                prevQuarterMid, prevQuarterMid.plusDays(30), InvoiceStatus.PAID, prevQuarterMid.plusDays(21),
                "60kW DC Fast Charger Supply & Commissioning (Phase 1)", 300000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-002", clients.get("GreenMile Mobility Solutions"),
                prevQuarterMid.plusDays(3), prevQuarterMid.plusDays(33), InvoiceStatus.PAID, prevQuarterMid.plusDays(28),
                "Fleet Depot 120kW Dual-Gun Charger Rollout", 400000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-003", clients.get("Deccan Hospitality Group"),
                prevQuarterLate, prevQuarterLate.plusDays(15), InvoiceStatus.PAID, prevQuarterLate.plusDays(12),
                "AC 22kW Smart Wallboxes (6 Units) - Resort Wing", 220000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-004", clients.get("Sahyadri Logistics & EV Fleet Pvt. Ltd."),
                prevQuarterLate.plusDays(4), prevQuarterLate.plusDays(34), InvoiceStatus.PAID, prevQuarterLate.plusDays(30),
                "EV Fleet Readiness & Load Audit - Bhiwandi Hub", 180000));

        // Overdue invoices across 15, 42, and 72 days overdue (triggers health score & collections alerts)
        batch.add(makeInvoice(orgId, userId, "VN-2026-005", clients.get("Sahyadri Logistics & EV Fleet Pvt. Ltd."),
                today.minusDays(102), today.minusDays(72), InvoiceStatus.OVERDUE, null,
                "120kW DC Hub Charger Hardware Tranche 2", 240000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-006", clients.get("Deccan Hospitality Group"),
                today.minusDays(57), today.minusDays(42), InvoiceStatus.OVERDUE, null,
                "Annual Charger Uptime SLA & Preventive AMC", 115000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-007", clients.get("GreenMile Mobility Solutions"),
                today.minusDays(45), today.minusDays(15), InvoiceStatus.OVERDUE, null,
                "OCPP Telemetry Software & Firmware Calibration", 100000));

        // Current quarter paid invoices (Kalyani growing strongly!)
        batch.add(makeInvoice(orgId, userId, "VN-2026-008", clients.get("Kalyani Tech Park Infra Ltd."),
                currQuarterEarly, currQuarterEarly.plusDays(25), InvoiceStatus.PAID, currQuarterEarly.plusDays(19),
                "Tower B Basement EV Charging Bay (8x 22kW + 1x 60kW)", 550000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-009", clients.get("MetroSquare Commercial Estates"),
                currQuarterMid, currQuarterMid.plusDays(20), InvoiceStatus.PAID, currQuarterMid.plusDays(14),
                "Commercial Parking EV Retrofit & Meter Integration", 340000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-010", clients.get("Kalyani Tech Park Infra Ltd."),
                today.minusDays(16), today.minusDays(2), InvoiceStatus.PAID, today.minusDays(1),
                "Quarterly Charger Uptime SLA & Load Balancing", 145000));

        // Sent / Upcoming inflows (powers 7 / 30 / 90 day cashflow forecast!)
        batch.add(makeInvoice(orgId, userId, "VN-2026-011", clients.get("MetroSquare Commercial Estates"),
                today.minusDays(12), today.plusDays(5), InvoiceStatus.SENT, null,
                "BKC Commercial Annex DC Charger Commissioning", 265000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-012", clients.get("Indus Industrial Parks LLP"),
                today.minusDays(8), today.plusDays(22), InvoiceStatus.SENT, null,
                "Sanand Logistics Park EV Bay Turnkey Deployment", 380000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-013", clients.get("Kalyani Tech Park Infra Ltd."),
                today.minusDays(3), today.plusDays(45), InvoiceStatus.SENT, null,
                "Phase 3 Solar-Integrated EV Canopy Engineering", 295000));
        batch.add(makeInvoice(orgId, userId, "VN-2026-014", clients.get("Indus Industrial Parks LLP"),
                today, today.plusDays(30), InvoiceStatus.DRAFT, null,
                "Annual Spare Parts & Relay Maintenance Retainer", 90000));

        for (Invoice inv : batch) {
            invoiceStore.save(inv);
        }
    }

    private Invoice makeInvoice(String orgId, String userId, String number, Client client,
                                LocalDate issueDate, LocalDate dueDate, InvoiceStatus status,
                                LocalDate paymentDate, String description, double subtotalVal) {
        BigDecimal subtotal = BigDecimal.valueOf(subtotalVal);
        BigDecimal gst = subtotal.multiply(BigDecimal.valueOf(0.18));
        BigDecimal total = subtotal.add(gst);

        Invoice inv = new Invoice();
        inv.setId(UUID.randomUUID().toString());
        inv.setOrgId(orgId);
        inv.setInvoiceNumber(number);
        inv.setClientId(client != null ? client.getId() : null);
        inv.setClientName(client != null ? client.getName() : "VoltNest Client");
        inv.setClientEmail(client != null ? client.getEmail() : "billing@example.in");
        inv.setClientCompany(client != null ? client.getCompany() : "");
        inv.setClientPhone(client != null ? client.getPhoneNumber() : "");
        inv.setIssueDate(issueDate);
        inv.setDueDate(dueDate);
        inv.setStatus(status);
        inv.setSubtotal(subtotal);
        inv.setGstTotal(gst);
        inv.setTotalAmount(total);
        inv.setAmountPaid(status == InvoiceStatus.PAID ? total : BigDecimal.ZERO);
        inv.setBalanceDue(status == InvoiceStatus.PAID ? BigDecimal.ZERO : total);
        inv.setPaymentDate(paymentDate);
        inv.setCurrency("INR");
        inv.setSource("DEMO_SEED");
        inv.setCreatedBy(userId);
        inv.setUpdatedBy(userId);
        inv.setCreatedAt(issueDate.atTime(10, 30));

        InvoiceItem item = new InvoiceItem();
        item.setType(InvoiceItem.ItemType.SERVICE);
        item.setDescription(description);
        item.setQuantity(1);
        item.setRate(subtotal);
        item.setGstPercent(BigDecimal.valueOf(18));
        item.setLineSubtotal(subtotal);
        item.setLineGst(gst);
        item.setLineTotal(total);
        inv.setItems(List.of(item));
        return inv;
    }

    private void seedTransactions(String orgId, String userId, LocalDate today) {
        List<Transaction> txns = new ArrayList<>();
        LocalDate m2 = today.minusMonths(2);
        LocalDate m1 = today.minusMonths(1);

        // Income transactions (paid invoices)
        txns.add(makeTxn(orgId, userId, TransactionType.INCOME, 354000, m2.withDayOfMonth(6), "payment_received",
                "NEFT Receipt - Kalyani Tech Park (VN-2026-001)", "Kalyani Tech Park Infra Ltd.", "27AAACK4412L1Z4", 54000, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.INCOME, 472000, m2.withDayOfMonth(14), "payment_received",
                "RTGS Receipt - GreenMile Mobility (VN-2026-002)", "GreenMile Mobility Solutions", "07AABCG3309R1Z6", 72000, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.INCOME, 259600, m1.withDayOfMonth(4), "payment_received",
                "NEFT Receipt - Deccan Hospitality (VN-2026-003)", "Deccan Hospitality Group", "29AABCD7811K1Z9", 39600, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.INCOME, 212400, m1.withDayOfMonth(18), "payment_received",
                "IMPS Receipt - Sahyadri Logistics (VN-2026-004)", "Sahyadri Logistics & EV Fleet Pvt. Ltd.", "27AABCS9921H1Z1", 32400, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.INCOME, 649000, today.minusDays(22), "payment_received",
                "RTGS Receipt - Kalyani Tech Park Tower B (VN-2026-008)", "Kalyani Tech Park Infra Ltd.", "27AAACK4412L1Z4", 99000, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.INCOME, 401200, today.minusDays(11), "payment_received",
                "NEFT Receipt - MetroSquare Commercial (VN-2026-009)", "MetroSquare Commercial Estates", "27AABCM5502Q1Z3", 61200, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.INCOME, 171100, today.minusDays(1), "payment_received",
                "NEFT Receipt - Kalyani SLA Qtr (VN-2026-010)", "Kalyani Tech Park Infra Ltd.", "27AAACK4412L1Z4", 26100, false, true));

        // Expenses across categories (with GST/ITC metadata + a couple uncategorized for insights)
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 485000, m2.withDayOfMonth(10), "hardware",
                "60kW Power Rectifier & OCPP Controller Modules", "Delta Power Electronics India", "27AAACD1209F1Z2", 87300, true, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 295000, m2.withDayOfMonth(28), "salaries",
                "Engineering & Field Technicians Monthly Payroll", "VoltNest Payroll", null, 0, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 68000, m2.withDayOfMonth(5), "rent",
                "Baner Biz Park Office & Testing Lab Lease", "Baner Infra Holdings", "27AABCB8821M1Z7", 12240, true, true));

        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 360000, m1.withDayOfMonth(9), "hardware",
                "Type-2 EV Charging Guns & Armored Copper Cabling", "Polycab Industrial Systems", "27AAACP4432E1Z5", 64800, true, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 310000, m1.withDayOfMonth(28), "salaries",
                "Engineering & Field Technicians Monthly Payroll", "VoltNest Payroll", null, 0, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 68000, m1.withDayOfMonth(5), "rent",
                "Baner Biz Park Office & Testing Lab Lease", "Baner Infra Holdings", "27AABCB8821M1Z7", 12240, true, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 42500, m1.withDayOfMonth(15), "software",
                "AWS IoT Telemetry + OCPP Cloud Hosting", "Amazon Web Services India", "29AAACA8871P1Z9", 7650, true, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 34000, m1.withDayOfMonth(21), "marketing",
                "EV Expo Mumbai Booth & B2B Lead Outreach", "GreenTech Events LLP", "27AABCG7712K1Z1", 6120, true, true));

        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 412000, today.minusDays(18), "hardware",
                "DC Charger Enclosures & Surge Protection Kits", "Schneider Electric India", "27AAACS3391D1Z8", 74160, true, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 318000, today.minusDays(5), "salaries",
                "Engineering & Field Technicians Monthly Payroll", "VoltNest Payroll", null, 0, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 68000, today.minusDays(20), "rent",
                "Baner Biz Park Office & Testing Lab Lease", "Baner Infra Holdings", "27AABCB8821M1Z7", 12240, true, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 28500, today.minusDays(12), "fuel",
                "Site Survey & Installation Fleet Diesel/Tolls", "HPCL Fleet Card", null, 0, false, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 19400, today.minusDays(9), "utilities",
                "3-Phase Lab Testing Power & Fiber Internet", "MSEDCL Commercial", null, 0, false, true));

        // 2 uncategorized / missing receipt items so compliance & AI insights flag exact corrective actions
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 32500, today.minusDays(7), "uncategorized",
                "UPI/NEFT Switchgear Emergency Procurement", "Shree Electricals Pune", null, 5850, false, false));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 18900, today.minusDays(4), "uncategorized",
                "Site Commissioning Logistics & Crane Hire", "Western Crane Services", null, 3402, false, false));

        // Scheduled upcoming outflows for Cashflow 7/30/90 day projection
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 145000, today.plusDays(6), "hardware",
                "Scheduled Payment - Rectifier Batch Delivery", "Delta Power Electronics India", "27AAACD1209F1Z2", 26100, true, true));
        txns.add(makeTxn(orgId, userId, TransactionType.EXPENSE, 68000, today.plusDays(18), "rent",
                "Scheduled Lease - Baner Biz Park Office", "Baner Infra Holdings", "27AABCB8821M1Z7", 12240, true, true));

        for (Transaction t : txns) {
            transactionStore.save(t);
        }
    }

    private Transaction makeTxn(String orgId, String userId, TransactionType type, double amountVal,
                                LocalDate date, String category, String description, String vendor,
                                String gstin, double gstVal, boolean itcEligible, boolean hasReceipt) {
        Transaction t = new Transaction();
        t.setId(UUID.randomUUID().toString());
        t.setOrgId(orgId);
        t.setType(type);
        t.setAmount(BigDecimal.valueOf(amountVal));
        t.setCurrency("INR");
        t.setTransactionDate(date);
        t.setCategory(category);
        t.setDescription(description);
        t.setVendor(vendor);
        t.setVendorName(vendor);
        t.setVendorGstin(gstin);
        t.setGstAmount(gstVal > 0 ? BigDecimal.valueOf(gstVal) : BigDecimal.ZERO);
        t.setItcEligible(itcEligible);
        t.setHasReceipt(hasReceipt);
        t.setBankMatched(true);
        t.setSource("DEMO_SEED");
        t.setStatus("COMPLETED");
        t.setCreatedBy(userId);
        t.setUpdatedBy(userId);
        t.setIdempotencyKey("demo:" + orgId + ":" + date + ":" + amountVal + ":" + description.hashCode());
        return t;
    }
}
