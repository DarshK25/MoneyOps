package com.moneyops.admin.dto;

public record EventReplayResult(
        int matched,
        int replayed,
        boolean dryRun,
        String message
) {
}
