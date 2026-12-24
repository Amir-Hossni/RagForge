# Docker Commands & Deployment Guide

This guide covers configuring, building, running, monitoring, and managing all RagForge services using Docker Compose.

---

## 1. Docker Services Overview

All services defined in [`Docker/docker-compose.yaml`](docker-compose.yaml) communicate over the `backend` bridge network:

| Service | Container | Host Port(s) | Purpose |
|---|---|---|---|
| `fastapi` | `fastapi` | `8000` | FastAPI application (runs `alembic upgrade head` via `entrypoint.sh` before Uvicorn) |
| `nginx` | `nginx` | `80` | Reverse proxy in front of `fastapi` |
| `pgvector` | `pgvector` | `5430:5432` | PostgreSQL 18 with `pgvector` extension |
| `qdrant` | `Qdrant` | `6333`, `6334` | Qdrant vector database (REST & gRPC) |
| `rabbitmq` | `rabbitmq` | `127.0.0.1:5672`, `127.0.0.1:15672` | RabbitMQ AMQP broker & Management UI for Celery |
| `redis` | `redis` | `127.0.0.1:6379` | Redis result backend for Celery |
| `prometheus` | `prometheus` | `9090` | Metrics collection and scraping |
| `grafana` | `grafana` | `3000` | Monitoring dashboards |
| `node-exporter` | `node-exporter` | `9100` | Host/system metrics exporter |
| `postgres-exporter` | `Postgre-exporter` | `9187` | PostgreSQL metrics exporter |

### Service URLs

| Service | URL |
|---|---|
| FastAPI | http://localhost:8000 |
| FastAPI Swagger Docs | http://localhost:8000/docs |
| FastAPI through Nginx | http://localhost |
| PostgreSQL | `localhost:5430` |
| Qdrant Dashboard | http://localhost:6333/dashboard |
| RabbitMQ Management UI | http://localhost:15672 |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

---

## 2. Environment Setup

Create the required environment files from their templates before starting the stack:

```bash
cd Docker/env
cp .env.example.app .env.app
cp .env.example.postgres .env.postgres
cp .env.example.postgres-exporter .env.postgres-exporter
cp .env.example.grafana .env.grafana
cp .env.example.rabbitmq .env.rabbitmq
cp .env.example.redis .env.redis
```

For `alembic.ini` (copied into the `fastapi` image by `Docker/ragapp/Dockerfile`):

```bash
# From the repository root
cp alembic.ini.example alembic.ini
```

Update credentials in each `.env.*` file as needed (ensure `POSTGRES_HOST=pgvector`, `POSTGRES_PORT=5432`, `CELERY_BROKER_URL`, and `CELERY_RESULT_BACKEND` in `Docker/env/.env.app` match your `pgvector`, `rabbitmq`, and `redis` settings).

---

## 3. Running & Building Services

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

# Start application and monitoring services
docker compose up -d --build fastapi nginx prometheus grafana node-exporter postgres-exporter
```

### Check Status & Validate Config

```bash
docker compose ps
docker compose config
```

### Rebuild FastAPI After Code Changes

Only `fastapi` has a `build` configuration in `docker-compose.yaml`:

```bash
docker compose up -d --build fastapi
```

Rebuild without cache:

```bash
docker compose build --no-cache fastapi
docker compose up -d fastapi
```

---

## 4. Logs & Container Access

```bash
# Follow all logs or specific service logs
docker compose logs -f
docker compose logs -f --tail=100 fastapi
docker compose logs -f pgvector rabbitmq redis

# Open a shell inside a container
docker compose exec fastapi sh
docker compose exec pgvector sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

---

## 5. Monitoring Configuration

Prometheus (`Docker/prometheus/prometheus.yaml`) scrapes:

| Job | Target | Metrics Path |
|---|---|---|
| `fastapi` | `fastapi:8000` | `/metrics_SS5gon1_11` |
| `postgres` | `postgres-exporter:9187` | `/metrics` |
| `prometheus` | `localhost:9090` | `/metrics` |
| `qdrant` | `qdrant:6333` | `/metrics` |
| `node-exporter` | `node-exporter:9100` | `/metrics` |

Reload Prometheus after editing `prometheus.yaml`:

```bash
curl -X POST http://localhost:9090/-/reload
# or
docker compose restart prometheus
```

---

## 6. Persistent Volumes

| Volume | Purpose |
|---|---|
| `pgvector_rag_data` | PostgreSQL database persistence |
| `qdrant_data` | Qdrant vector database persistence |
| `rabbitmq_data` | RabbitMQ broker data |
| `redis_data` | Redis append-only persistence |
| `prometheus_data` | Prometheus time-series data |
| `grafana_data` | Grafana dashboards and config |
| `fastapi_data` | FastAPI `/app/assets` volume |

### Stop, Restart, and Clean Up

```bash
# Stop containers (preserves state)
docker compose stop

# Stop and remove containers + network (preserves named volumes)
docker compose down

# WARNING: Permanently deletes containers, network, AND all named volumes
docker compose down -v
```
