package com.moneyops.events.envelope;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HexFormat;

/**
 * Wire format for domain events published by the transactional outbox.
 *
 * <p>New events are published as an envelope carrying a stable {@code eventId}
 * (the outbox row id) so consumers can deduplicate. Older messages that only
 * contain the raw business payload are still accepted; for those a stable id is
 * derived from the message bytes.</p>
 */
public record EventEnvelope(
        String eventId,
        String aggregateType,
        String aggregateId,
        String eventType,
        String orgId,
        String occurredAt,
        JsonNode payload
) {

    public static EventEnvelope parse(ObjectMapper mapper, String message) throws JsonProcessingException {
        JsonNode root = mapper.readTree(message);

        if (root.hasNonNull("eventId") && root.hasNonNull("eventType")) {
            JsonNode payload = root.path("payload");
            return new EventEnvelope(
                    root.path("eventId").asText(),
                    text(root, "aggregateType"),
                    text(root, "aggregateId"),
                    root.path("eventType").asText(),
                    text(root, "orgId"),
                    text(root, "occurredAt"),
                    payload
            );
        }

        // Legacy/raw payload (pre-envelope producer). Synthesize a stable id.
        return new EventEnvelope(
                sha256(message),
                "UNKNOWN",
                firstText(root, "invoiceId", "clientId", "transactionId", "id"),
                root.path("eventType").asText("UNKNOWN"),
                root.path("orgId").asText(""),
                root.path("timestamp").asText(null),
                root
        );
    }

    private static String text(JsonNode node, String field) {
        JsonNode value = node.get(field);
        return value == null || value.isNull() ? null : value.asText();
    }

    private static String firstText(JsonNode node, String... fields) {
        for (String field : fields) {
            JsonNode value = node.get(field);
            if (value != null && !value.isNull() && !value.asText().isBlank()) {
                return value.asText();
            }
        }
        return "";
    }

    private static String sha256(String value) {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(digest.digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException("SHA-256 unavailable", e);
        }
    }
}
