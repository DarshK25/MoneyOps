# MoneyOps Core Services & Developer Guide

AI-powered financial operations platform for Indian SMEs featuring collaborative multi-agent automation, real-time LiveKit voice orchestration, visual AI analytics, multi-bank CSV auto-categorization, and GST/TDS compliance intelligence.

> For the top-level product overview, live demo credentials (`demo@moneyops.in`), and animated feature clips, see [`../README.md`](../README.md).

---

## Visual Showcase

| AI Chat Visuals & Clean Trace | Bank Statement CSV Auto-Categorization | Market Intelligence & B2B Leads |
| :---: | :---: | :---: |
| ![AI Chat Visuals](../docs/assets/screenshots/04-ai-chat-visuals.png) | ![CSV Bank Import](../docs/assets/screenshots/05-transactions-csv-import.png) | ![Market Leads](../docs/assets/screenshots/06-market-leads-intel.png) |

---

## System Architecture

```mermaid
flowchart TB
    FE["Frontend (React 18 · Vite 7 · Tailwind · Recharts)<br/>Port 5173 / Vercel"] -->|HTTPS + Proxy| GW["API Gateway (Spring Cloud WebFlux)<br/>Port 8002<br/>JWT · Rate Limit · Tenant Context · CORS"]

    GW -->|/api/**| BE["Backend Core (Spring Boot 3.2 · Java 17)<br/>Port 8000 REST · Port 50051 gRPC"]
    GW -->|/api/v1/**| AI["AI Gateway (FastAPI · Python 3.10)<br/>Port 8005"]
    FE <-->|LiveKit WebRTC| VS["Voice Service (LiveKit Agent)<br/>Port 5001"]

    AI <-->|Workspace Context gRPC / HTTP| BE
    VS <-->|Intent & Action Turn| AI

    BE --> PG[("Neon PostgreSQL<br/>Transactions · Invoices · Clients · Orgs")]
    BE --> MG[("MongoDB Atlas<br/>Audit Logs · Documents · Org Memory")]
    GW --> RD[("Upstash Redis<br/>Rate Limiting · Job Queues")]
    AI --> PC[("Pinecone Vector DB<br/>Semantic Cache & RAG")]
    AI --> LLM["Groq · Anthropic · OpenAI · DuckDuckGo"]
```

---

## Microservices Overview

| Service | Stack | Local Port | Responsibilities |
| :--- | :--- | :---: | :--- |
| **API Gateway** | Spring Cloud Gateway / Java 17 | `8002` | Edge routing, JWT verification, Redis token-bucket rate limiting, `X-Org-Id` / `X-User-Id` header injection |
| **Backend Core** | Spring Boot 3.2 / Java 17 | `8000` / `50051` | REST + gRPC APIs, dual persistence, `DemoDataSeeder`, bulk CSV transaction import, PDF invoices, Razorpay |
| **AI Gateway** | Python 3.10 / FastAPI | `8005` | `MasterOrchestrator`, `workspace_context` loader, Recharts `visuals` builder, CSV LLM categorizer, Market + Lead agent |
| **Voice Service** | Python 3.10 / LiveKit Agents | `5001` | Silero VAD, Deepgram/Groq STT, ElevenLabs/Deepgram TTS, aiohttp CORS `/health/live` |
| **Frontend** | React 18 / Vite 7 / Tailwind | `5173` | 25+ workspace pages, `PageSkeletons` loading states, Recharts chat renderer, CSV preview table, one-click demo |

---

## Key New Capabilities & APIs

| Feature | Endpoints & Files | Description |
| :--- | :--- | :--- |
| **One-Click Demo Account** | `POST /api/auth/demo-login`<br/>`DemoDataSeeder.java` | Idempotently seeds `demo@moneyops.in` (`MoneyOps@2026`) + **VoltNest Energy Solutions Pvt. Ltd.** with clients, invoices, transactions, and compliance state |
| **Multi-Agent Workspace Context & Visuals** | `POST /api/v1/agent/chat`<br/>`workspace_context.py`<br/>`VisualResponseRenderer.jsx` | Loads full org data in parallel, computes a 5-factor Business Health Score (0–100), runs collaborating executors, returns Recharts visuals + clean `trace_summary` |
| **Bank Statement CSV Importer** | `POST /api/v1/agent/categorize-transactions`<br/>`POST /api/transactions/bulk-import`<br/>`csvStatementParser.js` | Parses HDFC / ICICI / SBI / Axis / Kotak / generic CSVs client-side, categorizes rows via rules + Groq LLM, previews/edits inline, deduplicates into PostgreSQL |
| **Org-Aware Market & Lead Agent** | `GET /api/v1/market/intelligence`<br/>`market_intelligence_service.py` | Dynamically builds industry/geography search queries, caches for 30 min, falls back via DuckDuckGo, and generates scored B2B Lead Cards |
| **Cold-Start & CORS Protection** | `Frontend/vercel.json`<br/>`keepAliveService.js`<br/>`.github/workflows/keep-warm.yml` | Same-origin health proxies (`/voice-health/live`, `/health/backend`, `/health/api-gateway`) + CORS headers on voice aiohttp server + 10-minute keep-warm workflow |

---

## Quick Start (Local Development)

**Prerequisites:** Java 17+, Maven 3.9+, Python 3.10+, Node.js 20+, PostgreSQL (Neon), MongoDB Atlas, Redis.

```bash
# 1. Configure secrets
cp .env.example .env

# 2. Backend Core
cd backend
mvn spring-boot:run -Dspring-boot.run.profiles=dev

# 3. API Gateway
cd ../api-gateway
mvn spring-boot:run -Dspring-boot.run.profiles=dev

# 4. AI Gateway
cd ../ai-gateway
pip install -r requirements.txt
python -m uvicorn app.main:app --host 0.0.0.0 --port 8005 --reload

# 5. Frontend
cd ../Frontend
npm install
npm run dev

# 6. Voice Service (optional for voice calls)
cd ../voice-service
pip install -r requirements.txt
python -m app.agent.entrypoint start
```

### Docker Compose (Full Stack)
```bash
docker compose up -d --build
```

---

## Required Environment Variables

| Category | Variables | Source |
| :--- | :--- | :--- |
| **Databases** | `DATABASE_URL`, `MONGODB_URI`, `REDIS_URL` | Neon PostgreSQL, MongoDB Atlas, Upstash Redis |
| **Security** | `JWT_SECRET`, `INTERNAL_SERVICE_TOKEN` | 256-bit shared secrets across services |
| **LLM & Search** | `GROQ_API_KEY`, `GROQ_API_KEY_FAST`, `ANTHROPIC_API_KEY`, `TAVILY_API_KEY` | Groq (primary), Anthropic (fallback), Tavily / DuckDuckGo |
| **Voice** | `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET`, `DEEPGRAM_API_KEY`, `ELEVENLABS_API_KEY` | LiveKit Cloud + STT/TTS providers |
| **OAuth & Mail** | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `RESEND_API_KEY` | Google Cloud Console, Resend |

---

## Project Structure

```text
MoneyOps/
├── api-gateway/        # Spring Cloud Gateway (JWT, tenant filter, Redis rate limiting)
├── backend/            # Spring Boot REST + gRPC core ledger, DemoDataSeeder, bulk CSV import
├── ai-gateway/         # FastAPI Multi-Agent OS, workspace_context, synthesizer, market + leads
├── voice-service/      # LiveKit WebRTC voice agent + CORS health server
├── Frontend/           # React 18 + Vite 7 + Tailwind + Recharts UI + Skeletons
├── monitoring/         # Prometheus, Grafana dashboards, Loki + Promtail configs
├── scripts/            # Compliance backfills & async Redis email/notification workers
└── docker-compose.yml  # Local full-stack container orchestration
```

---

## Security & Persistence Model

1. **PostgreSQL (Neon)** is the financial system of record for `organizations`, `users`, `clients`, `invoices`, `transactions`, `budgets`, `recurring_invoices`, `outbox`, and `idempotency_keys`.
2. **MongoDB Atlas** stores append-only `audit_logs`, uploaded `documents`, `org_memory`, `agent_audit_trail`, and team invites.
3. **API Gateway** verifies every JWT on protected routes and injects trusted `X-User-Id` and `X-Org-Id` headers downstream while stripping untrusted client headers.
4. **CORS & Internal gRPC:** CORS restricts browser origins explicitly; internal service-to-service endpoints enforce internal service tokens.

---

## Testing & Verification

```bash
# AI Gateway (FastAPI + Agents)
cd ai-gateway && python -m pytest tests/ -v

# Backend Core (Spring Boot + JPA + gRPC)
cd backend && mvn -B -e test

# API Gateway (WebFlux + Rate Limit Filters)
cd api-gateway && mvn -B -e test

# Frontend Production Bundle
cd Frontend && npm run build
```
