# Agent Inventory and Count

The “12 agents” phrasing is inaccurate. MoneyOps runs **6 agents at runtime**:
one orchestrator and five domain executors. The `app/agents/` directory has 23
Python modules, but most are legacy implementations, helpers, or shared
infrastructure that are not wired into the orchestrator.

## Runtime agents (6)

Created in `app/agents/master_orchestrator.py`:

| Agent | Role | Module | Responsibility |
| --- | --- | --- | --- |
| CEO / Master Orchestrator | `ceo` | `master_orchestrator.py` | Classifies intent, routes work, coordinates executors, produces strategic summaries. Does not execute mutations itself. |
| FinanceOps | `finance_ops` | `base_executor.py` (`FinanceExecutor`) | Invoices, clients, transactions, payments, documents, balances, analytics. |
| Compliance | `compliance` | `base_executor.py` (`ComplianceExecutor`) | GST, TDS, audit readiness, compliance status. |
| Collections | `collections` | `base_executor.py` (`CollectionsExecutor`) | Reminders, overdue follow-up, collections queries. |
| TReDS | `treds` | `base_executor.py` (`TReDSExecutor`) | Invoice discounting and TReDS queries. |
| Growth | `growth` | `growth.py` (`GrowthExecutor`) | Forecasting, trends, segmentation, pricing, retention, strategy. |

Count formula: **1 orchestrator + 5 executors = 6 agents**.

## Orchestrator infrastructure

These modules support the runtime but are not separate agents:

- `activity_stream.py`, `base_agent.py`, `business_context.py`,
  `finance_analytics.py`, `function_calling_agent.py`, `heartbeat.py`,
  `voice_helpers.py`
- `app/agentos/` (message bus, decision engine, governance, memory,
  observation, identity)
- `app/tools/tool_registry.py` (tools exposed to agents)

## Legacy / unwired modules

These files exist but are not part of the current executor map. Do not count
them as active agents unless they are wired into `master_orchestrator.py`:

`compliance_agent.py`, `enhanced_finance_agent.py`, `enhanced_market_agent.py`,
`finance_agent.py`, `general_agent.py`, `intelligent_agent.py`,
`intelligent_orchestrator.py`, `market_agent.py`, `moneyops_agent.py`,
`ner_agent.py`, `orchestrator_agent.py`, `sales_agent.py`.

## How to phrase the claim

Accurate:

- “6 runtime agents: 1 CEO orchestrator plus FinanceOps, Compliance,
  Collections, TReDS, and Growth executors.”
- “23 Python modules under `app/agents/`, of which 6 are active runtime agents.”

Avoid:

- “12 agents” unless the count includes unwired legacy files and is explicitly
  defined that way.
