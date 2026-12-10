# MoneyOps — AI-Powered Financial Operations & Voice Orchestration Platform

> **Autonomous finance co-pilot for Indian SMEs** combining a **Voice-to-Action LiveKit pipeline**, **collaborative multi-agent AI orchestrator with visual analytics**, **smart bank statement CSV auto-categorization**, **GST/ITC compliance tracking**, and **B2B market & lead intelligence** — live in production on Vercel & Render.

[![Live Demo](https://img.shields.io/badge/Live_App-moneyops--app.vercel.app-4CBB17?style=for-the-badge)](https://moneyops-app.vercel.app)
[![Demo Workspace](https://img.shields.io/badge/Demo_Account-demo%40moneyops.in-0EA5E9?style=for-the-badge)](#-try-the-live-demo-evaluator-guide)
[![Backend](https://img.shields.io/badge/Spring_Boot_3.2-Java_17-6DB33F?style=for-the-badge)](#architecture-overview)
[![AI Gateway](https://img.shields.io/badge/FastAPI-Multi--Agent_OS-009688?style=for-the-badge)](#multi-agent-intelligence--visual-outputs)

---

## Live Production URLs & Keep-Warm Architecture

| Layer | Host / Provider | Purpose |
| :--- | :--- | :--- |
| **Web App** | [`moneyops-app.vercel.app`](https://moneyops-app.vercel.app) | React 18 + Vite 7 + Tailwind + Recharts UI, same-origin API & health proxies |
| **API Gateway** | [`moneyops-api-gateway.onrender.com`](https://moneyops-api-gateway.onrender.com) | Spring Cloud Gateway (WebFlux), JWT validation, tenant isolation, Redis rate limiting |
| **Backend Core** | [`moneyops-backend.onrender.com`](https://moneyops-backend.onrender.com) | Spring Boot REST + gRPC, Neon PostgreSQL (financial ledger), MongoDB Atlas, demo seeder |
| **AI Gateway** | [`moneyops-ai-gateway.onrender.com`](https://moneyops-ai-gateway.onrender.com) | FastAPI Multi-Agent Orchestrator, workspace context engine, Recharts visual builder |
| **Voice Service** | [`moneyops-voice-service.onrender.com`](https://moneyops-voice-service.onrender.com) | LiveKit WebRTC voice agent, Silero VAD, Deepgram/Groq STT & TTS + CORS `/health/live` |
| **Keep-Warm CI** | `.github/workflows/keep-warm.yml` | Scheduled 10-minute ping + frontend `keepAliveService` probes to minimize cold starts |

---

## Interactive Feature Showcase (Real Captured UI)

### 1. End-to-End Platform Walkthrough (3.8s Clip)

![MoneyOps Platform Tour](docs/assets/clips/demo-platform-tour.gif)

---

### 2. Collaborative Multi-Agent Chat, Recharts Visuals & Clean Trace (Desktop + Mobile)

Unlike raw text bots, MoneyOps Orchestrator Chat loads the user's **complete workspace context in parallel** (org profile, clients, invoices, transactions, calculated 5-factor Business Health Score, compliance status, and live web intelligence), collaborates across **FinanceOps**, **Collections**, **Compliance**, and **Growth** executors, and renders interactive **Recharts visual cards** (KPI snapshot cards, 5-factor health breakdown bars, Revenue vs Expenses bar chart, Expense Breakdown donut chart, and Top Clients Billed vs Collected grouped bar chart) beside a clean per-agent timing trace on desktop and mobile drawer overlays.

![AI Chat Visual Intelligence Clip](docs/assets/clips/demo-ai-chat-visuals.gif)

![Top Clients and Expense Breakdown Charts](docs/assets/screenshots/08-ai-chat-clients-donut.png)

<details>
<summary>View High-Resolution Screenshots — Health Breakdown, Recharts Visuals & Mobile Responsive Chat</summary>

![Orchestrator Chat Visuals](docs/assets/screenshots/04-ai-chat-visuals.png)
![Mobile Orchestrator Chat](docs/assets/screenshots/07-ai-chat-mobile.png)

</details>

---

### 3. Net-Banking CSV Statement Importer & AI Auto-Categorization

Upload real Indian net-banking CSV statements (HDFC, ICICI, SBI, Axis, Kotak, or generic bank exports) or load the built-in sample statement. The parser auto-detects Date, Narration, Debit/Credit, Vendor, and GST applicability, invokes `/api/v1/agent/categorize-transactions` (rule heuristics + batched LLM fallback), lets users review/edit categories inline, and performs an **idempotent bulk import into PostgreSQL**.

![Bank Statement CSV Auto-Categorization Clip](docs/assets/clips/demo-csv-bank-import.gif)

<details>
<summary>View High-Resolution Screenshot — Bank Statement CSV Preview Modal</summary>

![Transactions CSV Importer](docs/assets/screenshots/05-transactions-csv-import.png)

</details>

---

### 4. Org-Aware Market Intelligence & B2B Lead Generation

Instead of generic headlines, Market Research Intelligence builds dynamic search queries tailored to the active business profile (`VoltNest Energy Solutions` — EV Charging & Smart Grid, Bengaluru), caches results for instant loads, falls back cleanly across search providers, scores source relevance, and synthesizes **Qualified B2B Lead Cards** with fit score, recommended offer, and estimated deal size.

![Market Intelligence and B2B Lead Generation Clip](docs/assets/clips/demo-market-leads.gif)

<details>
<summary>View High-Resolution Screenshot — Market Insights & Cited Sources</summary>

![Market Intelligence](docs/assets/screenshots/06-market-leads-intel.png)

</details>

---

## Try the Live Demo (Evaluator Guide)

No account setup or manual seeding required. On **Sign In** or **Sign Up**, click **"Enter Demo Workspace"** (or sign in using the public demo credentials below):

- **Email:** `demo@moneyops.in`
- **Password:** `MoneyOps@2026`
- **Notice:** Actions performed inside this shared demo workspace (`VoltNest Energy Solutions Pvt. Ltd.`) are recorded, and starter visual chat history persists seamlessly across sessions.

![One-Click Demo Access with Dark Laser Grid Sign In](docs/assets/screenshots/02-demo-signin-lasers.png)

### Seeded Business Universe & Expected AI Outcomes

The backend `DemoDataSeeder` idempotently populates **VoltNest Energy Solutions Pvt. Ltd.** (Bengaluru, EV Charging Infrastructure) so every dashboard, chart, and AI query immediately surfaces realistic, actionable findings:

| Seeded Scenario | What's in the Database | Expected Insight / Actionable Output |
| :--- | :--- | :--- |
| **Revenue vs Operating Ledger** | 6 active B2B clients, 10–14 invoices (`₹11.40L+` collected, `₹4.05L` overdue), categorized + uncategorized expenses | Dashboard & Chat KPIs show **Net Profit** & **~60% operating margin**, plus monthly trend bars |
| **Health Score Diagnostics** | Overdue receivables (`BluePeak`, `Deccan Cold Chain`, `MetroBuild`) + missing GST receipts / uncategorized POS lines | Ask *"Why is our business health score low?"* → Chat returns the **5-factor Health Breakdown** pinpointing collection drag & ITC hygiene gaps |
| **CSV Bank Statement Import** | Uncategorized POS debit + built-in 7-row multi-bank sample CSV | Upload or load sample statement → Auto-categorizes `software`, `hardware`, `fuel`, `utilities`, `income` & deduplicates on re-import |
| **Market & Lead Radar** | Karnataka EV charging profile (`29AABCV4819K1Z5`) | Market Intelligence surfaces PM E-DRIVE subsidies, BESCOM grid news, and **3+ qualified B2B buyer leads** (`₹9L–₹22L` deal estimates) |

---

## Architecture Overview

```mermaid
flowchart LR
    User["Browser / Mic<br/>React 18 + Vite 7 (Vercel)"] -->|HTTPS / Same-Origin Proxy| APIGW["API Gateway (:8002)<br/>Spring Cloud WebFlux<br/>JWT · Rate Limit · Tenant Context"]
    User <-->|WebRTC Audio| Voice["Voice Service (:5001)<br/>LiveKit · Silero VAD<br/>Deepgram/Groq STT & TTS"]

    APIGW --> Backend["Backend Core (:8000)<br/>Spring Boot 3.2 · REST + gRPC (:50051)"]
    APIGW --> AIGW["AI Gateway (:8005)<br/>FastAPI · Master Orchestrator"]
    Voice <-->|Intent & Tool Calls| AIGW
    AIGW <-->|REST + gRPC Context| Backend

    Backend --> PG[("Neon PostgreSQL<br/>Ledger · Invoices · Clients · Orgs")]
    Backend --> Mongo[("MongoDB Atlas<br/>Audit Logs · Docs · Memory")]
    APIGW --> Redis[("Upstash Redis<br/>Rate Limits · Async Queues")]
    Backend --> Redis
    AIGW --> Pinecone[("Pinecone + Semantic Cache<br/>RAG & Conversation Memory")]
    AIGW --> LLM["Multi-LLM Router<br/>Groq · Anthropic · OpenAI + Web Search"]
```

---

## Multi-Agent Intelligence & Visual Outputs

```mermaid
flowchart TD
    Q["User Prompt (Chat or Voice)"] --> MO["Master Orchestrator"]
    MO --> CTX["Parallel Workspace Context Loader<br/>(Org Profile · Invoices · Transactions · Clients · Compliance · Web)"]
    CTX --> PLAN{"Holistic vs Targeted?"}
    PLAN -->|Holistic Health / Business Review| COLLAB["Parallel Agent Collaboration"]
    PLAN -->|Targeted Operation| SINGLE["Specialist Domain Executor"]

    COLLAB --> FIN["FinanceOps Executor<br/>Cash · Margin · Health Score"]
    COLLAB --> COL["Collections Executor<br/>Overdue Follow-ups · Recovery Plan"]
    COLLAB --> CMP["Compliance Executor<br/>GSTIN · Deadlines · ITC Hygiene"]
    COLLAB --> GRW["Growth Executor<br/>Market Signals · B2B Lead Gen"]

    FIN --> SYN["Grounded Synthesizer<br/>(Strict No-Raw-JSON Guardrails)"]
    COL --> SYN
    CMP --> SYN
    GRW --> SYN
    SINGLE --> SYN

    SYN --> OUT["Rich Markdown Answer +<br/>Recharts Visual Blocks + Clean Agent Trace"]
```

---

## Core Pages & Landing Experience

![MoneyOps Landing Hero](docs/assets/screenshots/01-landing-hero.png)
![VoltNest Analytics Dashboard](docs/assets/screenshots/03-dashboard-voltnest.png)

---

## Developer Quick Start (Local Setup)

### Prerequisites
- **Java 17+**, **Maven 3.9+**
- **Python 3.10+**
- **Node.js 20+** & npm
- Cloud / local credentials for **PostgreSQL**, **MongoDB**, **Redis**, and **Groq API Key** (plus LiveKit/Deepgram keys for Voice)

### 1. Configure Environment
```bash
git clone https://github.com/DarshK25/MoneyOps.git
cd MoneyOps
cp MoneyOps/.env.example MoneyOps/.env
```

### 2. Run Core Services
```bash
# Terminal 1 — Backend Core (:8000 REST, :50051 gRPC)
cd MoneyOps/backend
mvn spring-boot:run -Dspring-boot.run.profiles=dev

# Terminal 2 — API Gateway (:8002 Edge Router)
cd MoneyOps/api-gateway
mvn spring-boot:run -Dspring-boot.run.profiles=dev

# Terminal 3 — AI Gateway (:8005 FastAPI Multi-Agent OS)
cd MoneyOps/ai-gateway
pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port 8005 --reload

# Terminal 4 — Frontend (:5173 Vite Dev Server)
cd MoneyOps/Frontend
npm install
npm run dev

# Terminal 5 (Optional) — Voice Service (:5001 LiveKit Worker + /health/live)
cd MoneyOps/voice-service
pip install -r requirements.txt
python -m app.agent.entrypoint start
```

---

## Verification & Test Suites

```bash
# AI Gateway (355 unit & regression tests)
cd MoneyOps/ai-gateway
python -m pytest tests/ --tb=short

# Backend Core (94 JUnit tests covering auth, invoices, transactions, gRPC, tracing)
cd MoneyOps/backend
mvn -B -e test

# API Gateway (22 WebFlux filter & rate-limit tests)
cd MoneyOps/api-gateway
mvn -B -e test

# Frontend Production Bundle
cd MoneyOps/Frontend
npm run build
```

---

## Repository Map & Further Reading

- [`MoneyOps/README.md`](MoneyOps/README.md) — Detailed microservice internals, endpoints, and security model
- [`docs/architecture.md`](docs/architecture.md) — Deep system architecture & component interactions
- [`docs/DATABASE_OWNERSHIP.md`](docs/DATABASE_OWNERSHIP.md) — PostgreSQL vs MongoDB boundaries & migration notes
- [`docs/VOICE_PIPELINE.md`](docs/VOICE_PIPELINE.md) — LiveKit WebRTC, STT/TTS, and voice-to-action flows
- [`render.yaml`](render.yaml) & [`.github/workflows/`](.github/workflows) — Blueprints, CI checks, and keep-warm schedules
