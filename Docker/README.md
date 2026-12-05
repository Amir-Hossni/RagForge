# RagForge — Docker Deployment Guide

This guide documents the containerized deployment and observability stack for **RagForge**. For application architecture, API endpoints, and local non-Docker development, see the [root `README.md`](../README.md).

All services are defined in [`Docker/docker-compose.yaml`](docker-compose.yaml). **Run every `docker compose` command from the `Docker/` directory.**

---

## Table of Contents

- [Docker Deployment Overview](#docker-deployment-overview)
- [Architecture and Services](#architecture-and-services)
- [Prerequisites](#prerequisites)
- [Docker Directory Structure](#docker-directory-structure)
- [Environment Configuration](#environment-configuration)
- [Docker Compose Configuration](#docker-compose-configuration)
- [Starting the Environment](#starting-the-environment)
- [Stopping the Environment](#stopping-the-environment)
- [Rebuilding Services](#rebuilding-services)
- [Viewing Logs](#viewing-logs)
- [Accessing Running Containers](#accessing-running-containers)
- [Database Operations](#database-operations)
- [Nginx Configuration](#nginx-configuration)
- [Monitoring with Prometheus and Grafana](#monitoring-with-prometheus-and-grafana)
- [Exporters](#exporters)
- [Volumes and Persistent Data](#volumes-and-persistent-data)
- [Troubleshooting](#troubleshooting)
- [Cleanup and Reset Operations](#cleanup-and-reset-operations)

---

## Docker Deployment Overview

The Docker stack runs the RagForge FastAPI application behind an Nginx reverse proxy alongside:
- **PostgreSQL 18 with `pgvector`** for relational storage (`projects`, `assets`, `chunks`) and optional vector storage (`VECTOR_DB_BACKEND=PGVECTOR`).
- **Qdrant** for dedicated vector similarity storage (`VECTOR_DB_BACKEND=QDRANT`).
- **Prometheus**, **Grafana**, **PostgreSQL Exporter**, and **Node Exporter** for application, database, vector store, and host metrics.

On startup, the `fastapi` container executes [`Docker/ragapp/entrypoint.sh`](ragapp/entrypoint.sh), which automatically runs `alembic upgrade head` before launching Uvicorn on port `8000`.

---

## Architecture and Services

All containers attach to a shared bridge network named **`backend`** and use `restart: always`.

| Service | Container Name | Image / Build | Host Port(s) | Dependencies | Purpose |
|---|---|---|---|---|---|
| `fastapi` | `fastapi` | Built from `..` via `Docker/ragapp/Dockerfile` | `8000:8000` | `pgvector` (`service_healthy`), `qdrant` (`service_started`) | RagForge FastAPI backend (4 Uvicorn workers) |
| `nginx` | `nginx` | `nginx:stable-perl` | `80:80` | `fastapi` | Reverse proxy for `/` and `/metrics_SS5gon1_11` |
| `pgvector` | `pgvector` | `pgvector/pgvector:0.8.7-pg18-trixie` | `5430:5432` | — | PostgreSQL 18 database with `pgvector` extension |
| `qdrant` | `Qdrant` | `qdrant/qdrant:v1-unprivileged` | `6333:6333`, `6334:6334` | — | Qdrant HTTP API/dashboard (`6333`) & gRPC (`6334`) |
| `prometheus` | `prometheus` | `prom/prometheus:v3-distroless` | `9090:9090` | — | Metrics scraper & TSDB |
| `grafana` | `grafana` | `grafana/grafana:13.1` | `3000:3000` | `prometheus` | Metrics visualization UI |
| `node-exporter` | `node-exporter` | `prom/node-exporter:v1-distroless` | `9100:9100` | — | Host OS CPU, memory, disk, and network metrics |
| `postgres-exporter` | `Postgre-exporter` | `prometheuscommunity/postgres-exporter:v0` | `9187:9187` | `pgvector` | PostgreSQL metrics exporter for Prometheus |

### Service Communication Flow

- External HTTP traffic reaches **Nginx** on `http://localhost` (port `80`) or directly reaches **FastAPI** on `http://localhost:8000`.
- Inside the `backend` network, services resolve each other by service name (`fastapi:8000`, `pgvector:5432`, `qdrant:6333`, `postgres-exporter:9187`, `node-exporter:9100`, `prometheus:9090`).
- Host-side PostgreSQL clients connect on `localhost:5430` (mapped to container port `5432`).

---

## Prerequisites

- **Docker Engine** and **Docker Compose v2** (`docker compose version`)
- Repository root files required for the `fastapi` image build:
  - `alembic.ini` must exist in the repository root (`cp alembic.ini.example alembic.ini` from the root directory before building, because `Docker/ragapp/Dockerfile` copies `alembic.ini` from context `..` and `alembic.ini` is gitignored).
- Environment files created in `Docker/env/` from the provided templates.

---

## Docker Directory Structure

```text
Docker/
├── .env.example                      # Unused legacy template (docker-compose.yaml uses Docker/env/)
├── .gitignore                        # Ignores env/.env* (except templates) and alembic.ini
├── README.md                         # This file
├── docker-compose.yaml               # Full stack definition
├── env/
│   ├── .env.example.app              # Template for FastAPI app env
│   ├── .env.example.grafana          # Template for Grafana env
│   ├── .env.example.postgres         # Template for PostgreSQL env
│   ├── .env.example.postgres-exporter# Template for Postgres Exporter env
│   ├── .env.app                      # (gitignored) FastAPI environment variables
│   ├── .env.grafana                  # (gitignored) Grafana credentials/settings
│   ├── .env.postgres                 # (gitignored) PostgreSQL credentials
│   └── .env.postgres-exporter        # (gitignored) Postgres Exporter DSN/credentials
├── nginx/
│   └── nginx.conf                    # Nginx virtual host & proxy config
├── prometheus/
│   └── prometheus.yaml               # Prometheus scrape configuration
└── ragapp/
    ├── Dockerfile                    # Python 3.14-slim + uv image build
    └── entrypoint.sh                 # Runs `alembic upgrade head` then CMD
```

---

## Environment Configuration

`docker-compose.yaml` injects per-service environment files from `Docker/env/` via `env_file:`. Copy each `.env.example.*` template to its corresponding `.env.*` file before starting the stack:

```bash
cd Docker
cp env/.env.example.app env/.env.app
cp env/.env.example.postgres env/.env.postgres
cp env/.env.example.grafana env/.env.grafana
cp env/.env.example.postgres-exporter env/.env.postgres-exporter
```

> **Note:** `env/.env*` files are ignored by `Docker/.gitignore`. Never commit real credentials or API keys.

### 1. `Docker/env/.env.app` (FastAPI Service)

Uses the same settings documented in the [root `README.md`](../README.md#environment-configuration), adjusted for container hostnames on the `backend` network:

- **PostgreSQL connection (must match `env/.env.postgres`):**
  ```env
  POSTGRES_USERNAME="postgres"
  POSTGRES_PASSWORD="<your-postgres-password>"
  POSTGRES_HOST="pgvector"
  POSTGRES_PORT=5432
  POSTGRES_MAIN_DATABASE="<your-db-name>"
  ```
- **Vector DB configuration:**
  - For Qdrant server mode (recommended because the container runs 4 Uvicorn workers):
    ```env
    VECTOR_DB_BACKEND="QDRANT"
    VECTOR_DB_URL="http://qdrant:6333"
    VECTOR_DB_DISTANCE_METRIC="cosine"
    ```
  - For PostgreSQL pgvector mode:
    ```env
    VECTOR_DB_BACKEND="PGVECTOR"
    VECTOR_DB_DISTANCE_METRIC="cosine"
    VECTOR_DB_PGVEC_STORAGE_TYPE="vector"
    VECTOR_DB_PGVEC_INDEX_THRESHOLD=1000
    ```
- **LLM & Embedding credentials:** Set `GENERATION_BACKEND`, `EMBEDDING_BACKEND`, model IDs, `EMBEDDING_MODEL_SIZE`, and provider API keys as needed.
  - Note: `Docker/docker-compose.yaml` does not currently define `extra_hosts` for `host.docker.internal`; if connecting to a host-local Ollama server on Linux, add `extra_hosts` or expose Ollama appropriately.

### 2. `Docker/env/.env.postgres` (`pgvector` Service)

```env
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<your-postgres-password>
POSTGRES_DB=<your-db-name>
```

The `pgvector` healthcheck (`pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}`) relies on these variables.

### 3. `Docker/env/.env.grafana` (`grafana` Service)

Based on `Docker/env/.env.example.grafana`:

```env
GF_SECURITY_ADMIN_USER=admin
GF_SECURITY_ADMIN_PASSWORD=<your-grafana-password>
GF_USEER_ALLOW_SIGN_UP=false
```

*(Note: `Docker/env/.env.example.grafana` contains `GF_USEER_ALLOW_SIGN_UP`; Grafana's standard setting name is `GF_USERS_ALLOW_SIGN_UP`.)*

### 4. `Docker/env/.env.postgres-exporter` (`postgres-exporter` Service)

Based on `Docker/env/.env.example.postgres-exporter`:

```env
DATA_SOURCE_URI=pgvector:5432/<your-db-name>?sslmode=disable
DATA_SOURCE_USER=postgres
DATA_SOURCE_PASSWORD=<your-postgres-password>
```

## Observability

Prometheus scrapes; Grafana draws. Targets are in `services/prometheus/prometheus.yml`:

`prometheus` · `notebookllm` (the app's `/metrics`) · `postgres` · `node` · `qdrant`

The app's own metrics are defined in one file, `src/shared/utils/metrics.py`. Beyond the usual HTTP
rate/errors/duration, they cover the parts that actually cost time here: per-stage ingest
duration, embedding latency and batch size, generation time-to-first-token and token counts,
retrieval latency and hit counts, and whether an answer was grounded.

Labels are deliberately bounded — `provider`, `model`, `stage` — and never carry a `chat_id`
or `asset_id`. Each distinct label value is a separate time series that is never reclaimed;
labelling by notebook id is the standard way to kill a Prometheus instance.

**Two dashboards are provisioned automatically**, along with the Prometheus data source — no
manual import, and nothing to add by hand:

| dashboard | what it is for |
| --- | --- |
| **NotebookLLM-minus — FastAPI Observability** | the app. Request rate, error share, p99 latency, requests in flight, plus ingest-stage duration and embedding/generation latency. A **PostgreSQL** row at the bottom carries database size, connections against the pool ceiling, insert/fetch rates and cache hit ratio — enough to tell whether a slow upload was the database or the model. |
| **PostgreSQL — notebookllm-minus** | the database in depth: 35 panels of connection, transaction, lock and I/O detail. Where you go when the row above says something is wrong. |
| **Host (node exporter) — notebookllm-minus** | the machine: CPU, memory, disk, network. 140 panels (Node Exporter Full, 1860). |

Both are adapted from community dashboards (16110 and 9628) with their queries rewritten onto
this project's metric names — `http_requests_total` rather than `fastapi_requests_total`,
`handler` rather than `path`, and a `$job` variable in place of `$app_name`.

`Docker/services/grafana/dashboards/` is watched on a 30-second interval, so editing a JSON there
updates Grafana without a restart.

**Four panels on the PostgreSQL dashboard are permanently empty**, and it is not a
misconfiguration: *Buffers (bgwriter)* and *Checkpoint Stats* read `pg_stat_bgwriter`
columns that PostgreSQL 17 moved to `pg_stat_checkpointer`. This runs PostgreSQL 18, so the
exporter's `stat_bgwriter` collector finds nothing — enabling it changes nothing, which is why
it is not enabled. *Lock tables* is empty for a related reason. `--collector.postmaster` **is**
enabled, because the *Start Time* panel needs it and it does work.

### Guardrails

With `GUARDRAILS_ENABLED=true` in `.env.app`, a guard model checks every question before the
answer model sees it, and checks the answer passage by passage as it streams. Each stage has
its own queue and worker, `celery-guardrail-input` and `celery-guardrail-output`. Checks are
micro-batched: a batch is judged as soon as `GUARDRAIL_BATCH_SIZE` checks are waiting **or**
`GUARDRAIL_BATCH_MAX_WAIT_S` has passed, so a lone request never waits for the batch to fill.

Watch `guardrail_batch_size`, `guardrail_wait_seconds` and `guardrail_verdicts_total` in
Prometheus. A `source="fail_mode"` verdict means a check could not complete (worker down,
timeout, guard output unparseable) and `GUARDRAIL_FAIL_MODE` decided instead.

### LLM tracing and prompt versions: Langfuse

Prometheus answers "how slow, how often". Langfuse answers "what did the model actually see and
say": one trace per chat answer, with the input guardrail, the query plan, each retrieval and
rerank, each sub-answer, the streamed synthesis and every output-guardrail check nested under it,
plus token usage per generation and the prompt version that produced it. Worker tasks (ingest
correction, Studio, memory, guardrail batches) continue the trace that queued them.

It is a compose profile, because it adds six containers (web, worker, postgres, clickhouse,
minio, redis):

```bash
cp env.example/.env.langfuse env/.env.langfuse     # fill in every REPLACE_ME
docker compose --profile langfuse up -d            # or COMPOSE_PROFILES=langfuse in Docker/.env
```

The UI is on **http://localhost:3001**. The `LANGFUSE_INIT_*` values create the org, project,
API keys and first user on first boot. Copy the two project keys into `env/.env.app` and set
`LANGFUSE_ENABLED=true` there. Then push the prompts once:

```bash
docker compose exec fastapi python ../scripts/langfuse_seed_prompts.py   # or locally: cd src && uv run python ../scripts/langfuse_seed_prompts.py
```

From then on, a prompt edited in the Langfuse UI goes live when the `production` label is moved
to it, within `LANGFUSE_PROMPT_CACHE_TTL` seconds and with no deploy. The locale files in
`src/application/prompts/locales/` stay the fallback: with Langfuse off or unreachable, the app
serves them unchanged. `LANGFUSE_CAPTURE_IO=false` keeps traces but redacts prompt and answer
text.

**`node_exporter` runs on the host, not as a container.** Docker Desktop's VM refuses the
`/` slave-propagation mount the container needs, and would report the VM rather than the
machine even if it did not. It is a `systemd --user` unit:

```bash
systemctl --user status node_exporter        # ~/.config/systemd/user/node_exporter.service
curl -s localhost:9100/metrics | head        # the binary is ~/.local/bin/node_exporter
loginctl enable-linger $USER                 # keep it running when logged out
```

Prometheus reaches it at `host.docker.internal:9100`, which resolves from Desktop's containers.
If the `node` target goes down, check the user service first — nothing in compose can restart it.

**`/nlp/health` is deliberately not scraped.** It performs a real embedding inference on every
call, so a 15-second scrape would fire a GPU inference four times a minute forever, pinning the
embedding model in VRAM and evicting the chat model. It stays an on-demand tool.

## Things that will catch you out

**The app has no host port of its own.** Everything goes through nginx on `NGINX_PORT` (8081),
which denies `/metrics` and forwards the client's address and scheme. Prometheus still reaches
the app internally at `fastapi:8000`. For a quick look from the host without nginx, use
`docker compose exec fastapi python -c "..."` or temporarily add a `ports:` block back.

**Everyone signs in.** The app is behind email + password accounts (`/login`). Each account
sees only its own notebooks. Set `AUTH_COOKIE_SECURE=true` in `env/.env.app` once the site is
served over HTTPS, and keep `DOCS_ENABLED=false` in production: `/docs` lists every route.

**One uvicorn worker, on purpose.** The lifespan builds a single provider cache and runs
Alembic under an advisory lock, and the Prometheus counters are per-process. With `--workers N`
a scrape hits one worker at random, counters appear to jump backwards, and `rate()` produces
nonsense. Scale with more containers; Prometheus will `sum()` them.

**GPU memory is the real constraint on a small card.** On an 8 GB GPU, `qwen3-embedding:8b`
(6.2 GB) and `gemma4:e4b` (9.6 GB) cannot both be resident, so Ollama evicts one to load the
other. A slow upload usually shows up as `nvidia_smi_memory_used_bytes` churning, not as
anything in the application metrics. `nvidia-exporter` needs the NVIDIA container toolkit
(`nvidia-ctk runtime configure --runtime=docker`); without it that one service fails to start
and the `gpu` scrape target sits DOWN.

**cAdvisor is the heaviest thing in the stack.** It runs privileged with `--housekeeping_interval=30s`
and `--docker_only=true` to keep it from using more CPU than the app it is watching. Drop it if
you do not need per-container graphs.

**Uploads are capped twice.** `MAX_FILE_SIZE` in `env/.env.app` (50 MB) and
`client_max_body_size` in `services/nginx/gateway.conf` (64 MB). Raise the app's and nginx will reject the
request with a 413 before the app ever sees it.

**A citation's highlight needs `PDF_LOADER=pymupdf` set in `env/.env.app` — it is not
inherited from anywhere.** This is the same class of failure as the `OLLAMA_HOST` one above:
`PDF_LOADER` defaults to `pymupdf` in `Settings` itself, but if `env/.env.app` was copied
from an older `env.example/` (or hand-edited before this default existed) and never got the
line added, nothing errors — uploads still work, citations still open at the right page, the
highlight is just silently never computed. Check it is actually present in the file the
container reads, not only in `.env.example`.

Real cost once it is set: pymupdf's word-by-word parsing is ~19x slower than `pypdf`, though
it runs in parallel across a process pool sized to how many CPUs the container can actually
use — checking both a `--cpus` quota and a `--cpuset-cpus` pin and taking the smaller, since
a quota alone is invisible to the usual affinity check. A container with no CPU limit set (the
default in this compose file) sees the host's full core count; one capped with `--cpus` or
`deploy.resources.limits.cpus` sees close to the serial cost once that quota is small. See
`PDF_LOADER` in `src/shared/utils/config.py` for the measurements.

## Troubleshooting

**Compose says `env file ... env/.env.X not found`** — that file is missing from `env/`; copy
it from `env.example/` and fill it in. If the missing file is `env/.env.nginx`, something is
still passing the old `--env-file` flags (a shell with `COMPOSE_ENV_FILES` exported, or a
systemd unit written before they were dropped) — remove them; nothing needs them now.

**`docker compose config` fails** — a YAML problem, and it names the line. Fix this before
anything else; nothing downstream will work.

**The app exits at startup** with a pydantic validation error — a required key is missing from
`env/.env.app`. The error names it.

**The app cannot reach Ollama** — from inside the container `localhost` is the container.
`OLLAMA_HOST` must be `host.docker.internal`, not `localhost`, and `ollama serve` must be
running on the host. (A stray `OLLAMA_BASE_URL` line does nothing — it is not a real setting
any more and is silently ignored, which is exactly the failure mode this fixes: `OLLAMA_HOST`
then keeps its `localhost` default and the app dials itself instead of the host.)

**A Prometheus target is DOWN** — check `http://localhost:9090/targets`. Targets are addressed
by compose service name on the `backend` network, so a DOWN target usually means that service
failed to start rather than a config error. `docker compose logs <service>`.

**Grafana shows "no data"** — almost always the data source URL. It must be
`http://prometheus:9090`, not `localhost:9090`.

**The build ships hundreds of megabytes of context** — BuildKit is disabled, so
`Dockerfile.dockerignore` is being ignored. See [The image](#the-image).