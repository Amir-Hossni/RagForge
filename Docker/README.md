# Docker Commands & Deployment Guide

This guide covers configuring, building, running, monitoring, and managing all **RagForge** services using Docker Compose.

> **Application Documentation:** For project overview, architecture, API reference, and local non-Docker development, see [`../README.md`](../README.md).

---

## 1. Docker Services & Network Overview

All 13 services defined in [`docker-compose.yaml`](docker-compose.yaml) communicate over the `backend` (`bridge`) Docker network:

| Service | Container | Host Port(s) | Container Port(s) | Purpose |
|---|---|---|---|---|
| `fastapi` | `fastapi` | `8000` | `8000` | FastAPI application (runs `alembic upgrade head` via `entrypoint.sh` before Uvicorn with 4 workers) |
| `celery-worker` | `celery-worker` | — | — | Celery worker consuming `default`, `file_processing`, and `data_indexing` queues |
| `celery-beat` | `celery-beat` | — | — | Celery Beat scheduler for periodic `clean_celery_executions_table` maintenance |
| `flower` | `flower` | `5555` | `5555` | Flower Celery monitoring dashboard |
| `nginx` | `nginx` | `80` | `80` | Reverse proxy in front of `fastapi` |
| `pgvector` | `pgvector` | `5430` | `5432` | PostgreSQL 18 with `pgvector` extension |
| `qdrant` | `Qdrant` | `6333`, `6334` | `6333`, `6334` | Qdrant vector database (REST & gRPC) |
| `rabbitmq` | `rabbitmq` | `127.0.0.1:5672`, `127.0.0.1:15672` | `5672`, `15672` | RabbitMQ AMQP broker & Management UI for Celery |
| `redis` | `redis` | `127.0.0.1:6379` | `6379` | Redis result backend for Celery |
| `prometheus` | `prometheus` | `127.0.0.1:9090` | `9090` | Metrics collection and scraping |
| `grafana` | `grafana` | `3000` | `3000` | Monitoring dashboards |
| `node-exporter` | `node-exporter` | `9100` | `9100` | Host/system metrics exporter (`pid: host`) |
| `postgres-exporter` | `Postgre-exporter` | `9187` | `9187` | PostgreSQL metrics exporter |

### Service URLs

| Service | URL |
|---|---|
| FastAPI | http://localhost:8000 |
| FastAPI Swagger Docs | http://localhost:8000/docs |
| FastAPI through Nginx | http://localhost |
| Flower Dashboard | http://localhost:5555 |
| PostgreSQL | `localhost:5430` |
| Qdrant Dashboard | http://localhost:6333/dashboard |
| RabbitMQ Management UI | http://localhost:15672 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

---

## 2. Service Dependencies & Health Checks

### Startup Dependencies (`depends_on`)

- `fastapi` waits for `pgvector`, `rabbitmq`, and `redis` (`service_healthy`), and `qdrant` (`service_started`).
- `celery-worker` and `celery-beat` wait for `rabbitmq`, `redis`, and `pgvector` (`service_healthy`).
- `flower` depends on `rabbitmq` and `celery-worker`.
- `nginx` waits for `fastapi` (`service_healthy`).
- `postgres-exporter` depends on `pgvector`; `grafana` depends on `prometheus`.

### Health Checks

| Service | Health Check Command | Interval / Timeout / Retries |
|---|---|---|
| `fastapi` | `python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/api/v1/')"` | `10s` / `5s` / `5` (`start_period: 20s`) |
| `pgvector` | `pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}` | `5s` / `5s` / `5` (`start_period: 10s`) |
| `rabbitmq` | `rabbitmq-diagnostics ping` | `30s` / `10s` / `5` |
| `redis` | `REDISCLI_AUTH="$$REDIS_PASSWORD" redis-cli ping \| grep -q PONG` | Docker defaults |

---

## 3. Environment & Initial Setup

Create the required environment files from their templates under `Docker/env/` before starting the stack:

```bash
cd Docker/env
cp .env.example.app .env.app
cp .env.example.postgres .env.postgres
cp .env.example.postgres-exporter .env.postgres-exporter
cp .env.example.grafana .env.grafana
cp .env.example.rabbitmq .env.rabbitmq
cp .env.example.redis .env.redis
```

For `alembic.ini` (copied into the application image by [`ragapp/Dockerfile`](ragapp/Dockerfile)):

```bash
# From the repository root
cp alembic.ini.example alembic.ini
```

Update credentials in each `.env.*` file as needed:
- In `Docker/env/.env.app`, ensure `POSTGRES_HOST=pgvector`, `POSTGRES_PORT=5432`, `VECTOR_DB_URL="http://qdrant:6333"` (when using the Qdrant container), `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, and `CELERY_FLOWER_PASSWORD` match your `pgvector`, `rabbitmq`, and `redis` settings.
- In `Docker/env/.env.example.app`, note that `CELERY_RESULT_BACKEND` has a trailing quote typo (`"""`)—replace it with a valid Redis URL (e.g., `"redis://:<password>@redis:6379/0"`).
- In `Docker/env/.env.example.grafana`, note that `GF_USEER_ALLOW_SIGN_UP` is a typo for `GF_USERS_ALLOW_SIGN_UP` if you want to configure Grafana sign-up behavior.

---

## 4. Running & Building Services

Run all Compose commands from the `Docker/` directory:

```bash
cd Docker
```

### Start All Services

```bash
docker compose up -d --build
```

### Start Specific Services

```bash
# Start core infrastructure first
docker compose up -d pgvector qdrant rabbitmq redis

# Start application, Celery, and monitoring services
docker compose up -d --build fastapi celery-worker celery-beat flower nginx prometheus grafana node-exporter postgres-exporter
```

### Check Status & Validate Config

```bash
docker compose ps
docker compose config
```

### Rebuild Application Image After Code Changes

`fastapi`, `celery-worker`, `celery-beat`, and `flower` all build from [`ragapp/Dockerfile`](ragapp/Dockerfile) (with build context `..`):

```bash
docker compose up -d --build fastapi celery-worker celery-beat flower
```

Rebuild a specific service (e.g., `fastapi`) without cache:

```bash
docker compose build --no-cache fastapi
docker compose up -d fastapi
```

---

## 5. Database Migrations & Entrypoint Behavior

[`ragapp/Dockerfile`](ragapp/Dockerfile) builds on `python:3.14-slim` using `uv`, sets `PYTHONPATH=/app/src`, copies `src/`, `alembic/`, and `alembic.ini`, and runs [`ragapp/entrypoint.sh`](ragapp/entrypoint.sh) as its entrypoint.

To avoid concurrent migration races across containers sharing the same image, `entrypoint.sh` runs `alembic upgrade head` **only** when the container command contains `uvicorn` (i.e., `fastapi`), before executing the container's `CMD` (`uvicorn rag_app.main:app --host 0.0.0.0 --port 8000 --workers 4`).

---

## 6. Reverse Proxy & Broker Configuration

- **Nginx ([`nginx/nginx.conf`](nginx/nginx.conf)):** Listens on port `80`, sets `client_max_body_size 100M`, uses Docker's internal DNS resolver (`127.0.0.11 valid=10s ipv6=off`) so rebuilt `fastapi` containers do not cause `502` errors, and proxies `/` and `/metrics_SS5gon1_11` to `http://fastapi:8000`.
- **RabbitMQ ([`rabbitmq/rabbitmq.conf`](rabbitmq/rabbitmq.conf)):** Configures `vm_memory_high_watermark.relative = 0.6`, `disk_free_limit.absolute = 2GB`, `management.tcp.port = 15672`, and console/file logging at `info` level.

---

## 7. Monitoring Configuration

Prometheus ([`prometheus/prometheus.yaml`](prometheus/prometheus.yaml)) scrapes on a `15s` interval:

| Job | Target | Metrics Path |
|---|---|---|
| `fastapi` | `fastapi:8000` | `/metrics_SS5gon1_11` |
| `postgres` | `postgres-exporter:9187` | `/metrics` |
| `prometheus` | `localhost:9090` | `/metrics` |
| `qdrant` | `qdrant:6333` | `/metrics` |
| `node-exporter` | `172.19.143.213:9100` | `/metrics` |

Reload Prometheus after editing `prometheus.yaml` (enabled via `--web.enable-lifecycle`):

```bash
curl -X POST http://localhost:9090/-/reload
# or
docker compose restart prometheus
```

---

## 8. Persistent Volumes & Cleanup

| Volume | Mounted In | Purpose |
|---|---|---|
| `pgvector_rag_data` | `pgvector` (`/var/lib/postgresql`) | PostgreSQL database persistence |
| `qdrant_data` | `qdrant` (`/qdrant/storage`) | Qdrant vector database persistence |
| `rabbitmq_data` | `rabbitmq` (`/var/lib/rabbitmq`) | RabbitMQ broker data |
| `redis_data` | `redis` (`/data`) | Redis append-only persistence |
| `prometheus_data` | `prometheus` (`/prometheus`) | Prometheus time-series data |
| `grafana_data` | `grafana` (`/var/lib/grafana`) | Grafana dashboards and config |
| `fastapi_data` | `fastapi`, `celery-worker`, `celery-beat` (`/app/assets`) | Shared uploaded files and runtime assets |
| `celery_beat_data` | `celery-beat` (`/app/celerybeat`) | Celery Beat scheduler state |

### Stop, Restart, and Clean Up

```bash
# Stop containers (preserves state)
docker compose stop

# Stop and remove containers + network (preserves named volumes)
docker compose down

# WARNING: Permanently deletes containers, network, AND all named volumes
docker compose down -v
```

---

## 9. Logs, Container Access & Troubleshooting

```bash
# Follow all logs or specific service logs
docker compose logs -f
docker compose logs -f --tail=100 fastapi
docker compose logs -f celery-worker celery-beat flower
docker compose logs -f pgvector rabbitmq redis

# Open a shell inside a container
docker compose exec fastapi sh
docker compose exec pgvector sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

### Common Issues

- **Flower configuration path:** In `docker-compose.yaml`, the `flower` service passes `--conf=flowerconfig.py` from `/app`, whereas the file is located at `src/rag_app/flowerconfig.py` in the image. If `flower` fails to locate `flowerconfig.py`, check `docker compose logs flower`.
- **`node-exporter` Prometheus target:** `Docker/prometheus/prometheus.yaml` currently sets the `node-exporter` target to `172.19.143.213:9100`. Update it to `node-exporter:9100` (or your host IP) if Prometheus reports the target as down.
