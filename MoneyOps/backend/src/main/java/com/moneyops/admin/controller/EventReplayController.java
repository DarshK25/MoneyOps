package com.moneyops.admin.controller;

import com.moneyops.admin.dto.EventReplayRequest;
import com.moneyops.admin.dto.EventReplayResult;
import com.moneyops.admin.service.EventReplayService;
import com.moneyops.shared.exceptions.BusinessRuleException;
import com.moneyops.shared.utils.OrgContext;
import lombok.RequiredArgsConstructor;
import org.springframework.http.ResponseEntity;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.UUID;

@RestController
@RequestMapping("/api/admin/events")
@RequiredArgsConstructor
public class EventReplayController {

    private final EventReplayService eventReplayService;

    @PreAuthorize("hasAnyRole('OWNER','ADMIN','SERVICE')")
    @PostMapping("/replay")
    public ResponseEntity<EventReplayResult> replay(@RequestBody EventReplayRequest request) {
        String orgId = OrgContext.getOrgId();
        if (orgId == null || orgId.isBlank()) {
            throw new BusinessRuleException("Organization context missing");
        }

        EventReplayResult result = eventReplayService.replay(
                UUID.fromString(orgId),
                request.from(),
                request.to(),
                request.dryRun()
        );
        return ResponseEntity.ok(result);
    }
}
