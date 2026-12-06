package com.moneyops.admin.dto;

import java.time.LocalDateTime;

public record EventReplayRequest(
        LocalDateTime from,
        LocalDateTime to,
        boolean dryRun
) {
}
