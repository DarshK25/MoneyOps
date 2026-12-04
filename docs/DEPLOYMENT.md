# CD Pipeline and Rollback

Workflow: `.github/workflows/cd.yml`
Triggers: push to `main` touching `MoneyOps/**`, or manual `workflow_dispatch`.

## Stages

1. **Build & push** five images to GHCR, tagged with the git SHA and `latest`:
   `backend`, `api-gateway`, `ai-gateway`, `voice-service`, `frontend`.
2. **Deploy staging** over SSH, `docker compose -f docker-compose.deploy.yml pull`
   then `up -d --remove-orphans`.
3. **Smoke test staging** (`MoneyOps/scripts/smoke_test.py`): gateway health,
   login, authenticated `/api/users/me`, AI Gateway health. A failure stops the
   pipeline.
4. **Deploy production** — gated by the `production` GitHub Environment, which
   should require a reviewer in repository settings.
5. **Smoke test production** with the same script.

## Required repository configuration

Variables (Settings → Secrets and variables → Actions → Variables):

| Name | Used by |
|---|---|
| `STAGING_URL` | staging deploy URL + smoke test base URL |
| `PRODUCTION_URL` | production deploy URL + smoke test base URL |

Secrets:

| Name | Purpose |
|---|---|
| `STAGING_HOST`, `STAGING_USER`, `STAGING_SSH_KEY`, `STAGING_PATH` | staging SSH deploy |
| `PRODUCTION_HOST`, `PRODUCTION_USER`, `PRODUCTION_SSH_KEY`, `PRODUCTION_PATH` | production SSH deploy |
| `SMOKE_EMAIL`, `SMOKE_PASSWORD` | authenticated smoke checks |
| `GITHUB_TOKEN` | provided automatically; used for GHCR push |

`STAGING_PATH` / `PRODUCTION_PATH` must contain the repo checkout with
`MoneyOps/docker-compose.deploy.yml` and a populated `.env`. Secrets stay on the
server (`.env`) or in the platform secret store; they are not committed.

## Server prerequisites

- Docker Engine + Compose v2
- `ghcr.io` login (the deploy host pulls private images)
- `.env` with database/Redis/Pinecone/LLM credentials
- The host checkout must be updated to the deployed commit before `compose pull`
  if the compose file changes (the workflow deploys the current checkout; add a
  `git fetch && git checkout` step if the host tracks the repo).

## Rollback

Every deploy is tagged with its commit SHA, so rollback is a tag swap:

```bash
cd /opt/moneyops/MoneyOps
export IMAGE_REGISTRY=ghcr.io/<owner>
export IMAGE_TAG=<previous-good-sha>
docker compose -f docker-compose.deploy.yml pull
docker compose -f docker-compose.deploy.yml up -d --remove-orphans
python3 scripts/smoke_test.py --base-url https://staging.example.com \
  --email "$SMOKE_EMAIL" --password "$SMOKE_PASSWORD"
```

Keep at least the last three SHA tags (`docker image prune` only removes
dangling images, not tagged releases). Database migrations are forward-only
Flyway migrations; a rollback must not downgrade the schema. If a release
includes a destructive migration, restore the pre-deploy database backup first
(see `docs/DISASTER_RECOVERY.md`).

## Limitations

- `docker compose up -d` recreates containers; expect a short connection blip.
  True zero-downtime blue-green requires an orchestrator or a reverse proxy with
  two backend pools and health-gated cutover. The pipeline is ready to be pointed
  at such a target.
- The staging/production jobs cannot be executed from a local machine; they
  require the secrets and hosts above. The smoke script was verified locally
  against the running stack (4/4 checks pass).
- Docker image tags use the commit SHA; `latest` is convenience only — deploy
  pinned SHAs in production.
