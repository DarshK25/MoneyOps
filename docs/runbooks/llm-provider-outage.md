# Runbook: LLM Provider Outage

Alerts: `HighLLMErrorRate` (p1), `SlowAgentExecution` (p2), `HighAgentExecutionErrorRate` (p1).

## 1. Identify the provider

```bash
curl -s http://localhost:8001/metrics | Select-String -Pattern "llm_invocation"
curl -s http://localhost:8001/health
docker compose logs --since=10m ai-gateway | Select-String -Pattern "llm_error|rate_limit|provider"
```

The multi-provider client routes by task type and already falls back across
providers. Confirm whether one provider or the whole chain is failing.

## 2. Fail over

- If a single provider is rate-limited/5xx, keep the fallback chain and wait for
  quota reset; no deploy is needed.
- If a provider key is invalid, rotate it in the root `.env` and restart the
  gateway:

```bash
docker compose up -d --force-recreate ai-gateway
```

- If all providers are down, the deterministic response path keeps finance
  operations working; announce degraded AI answers and disable voice if needed.

## 3. Verify

- `llm_invocation_errors_total` rate falls below 10%.
- A normal question returns a grounded answer.
- Voice session establishes and completes one turn.

## 4. Follow-up

Record which provider failed, the error class, and the failover time. Update
provider quotas or routing weights in `app/llm/multi_provider.py` if the same
provider keeps exhausting quota.
