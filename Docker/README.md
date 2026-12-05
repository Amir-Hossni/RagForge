# Docker Commands & Deployment Guide

This guide covers building, running, monitoring, and managing all application services using Docker Compose.

## 1. Docker Services Overview

The application consists of the following services:

| Service | Description | Port |
|---|---|---|
| `fastapi` | FastAPI application | `8000` |
| `nginx` | Reverse proxy | `80` |
| `pgvector` | PostgreSQL with pgvector extension | `5430:5432` |
| `qdrant` | Vector database | `6333`, `6334` |
| `prometheus` | Metrics collection and monitoring | `9090` |
| `grafana` | Monitoring dashboards | `3000` |
| `node-exporter` | System metrics exporter | `9100` |
| `postgres-exporter` | PostgreSQL metrics exporter | `9187` |

All services communicate through the Docker network:

`backend`

### Application URLs

| Service | URL |
|---|---|
| FastAPI | http://localhost:8000 |
| FastAPI through Nginx | http://localhost |
| PostgreSQL | localhost:5430 |
| Qdrant Dashboard | http://localhost:6333/dashboard |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 |

---

## 2. Navigate to Docker Directory

Run all Docker Compose commands from the `Docker` directory:

```bash
cd Docker
```

All commands below assume you are inside this directory.

---

## 3. Run the Entire Application

Start all services in detached mode:

```bash
sudo docker compose up -d
```

Build the FastAPI image if needed, then start all services:

```bash
sudo docker compose up -d --build
```

Check the status of all services:

```bash
sudo docker compose ps
```

Validate the Docker Compose configuration:

```bash
sudo docker compose config
```

---

## 4. Build and Rebuild Docker Images

### Build FastAPI Image

```bash
sudo docker compose build fastapi
```

### Rebuild FastAPI Image Without Cache

```bash
sudo docker compose build --no-cache fastapi
```

### Rebuild and Restart FastAPI

```bash
sudo docker compose up -d --build fastapi
```

### Rebuild All Services That Have Build Configurations

```bash
sudo docker compose build
```

> **Note:** Only FastAPI has a `build` configuration in the current Docker Compose file. The other services use prebuilt images.

### Pull Latest Images

```bash
sudo docker compose pull
```

### Pull a Specific Service Image

```bash
sudo docker compose pull qdrant
```

Replace `qdrant` with the desired service name.

---

## 5. Run Individual Services

You can start any service independently using:

```bash
sudo docker compose up -d <service_name>
```

### FastAPI

```bash
sudo docker compose up -d --build fastapi
```

FastAPI depends on:
- `qdrant`
- `pgvector`

Docker Compose starts these dependencies automatically when needed.

**Important:** The FastAPI entrypoint executes database migrations before starting Uvicorn:

```bash
alembic upgrade head
```

If migrations fail, FastAPI will not start.

### Nginx

```bash
sudo docker compose up -d nginx
```

### PostgreSQL / PGVector

```bash
sudo docker compose up -d pgvector
```

### Qdrant

```bash
sudo docker compose up -d qdrant
```

### Prometheus

```bash
sudo docker compose up -d prometheus
```

### Grafana

```bash
sudo docker compose up -d grafana
```

### Node Exporter

```bash
sudo docker compose up -d node-exporter
```

### PostgreSQL Exporter

```bash
sudo docker compose up -d postgres-exporter
```

---

## 6. Stop and Restart Services

### Stop All Services

```bash
sudo docker compose stop
```

### Stop a Specific Service

```bash
sudo docker compose stop fastapi
```

### Start Previously Stopped Services

```bash
sudo docker compose start
```

### Start a Specific Stopped Service

```bash
sudo docker compose start fastapi
```

### Restart All Services

```bash
sudo docker compose restart
```

### Restart a Specific Service

```bash
sudo docker compose restart fastapi
```

### Restart Multiple Services

```bash
sudo docker compose restart fastapi nginx
```

---

## 7. View Logs

### View Logs of All Services

```bash
sudo docker compose logs
```

### Follow Logs in Real Time

```bash
sudo docker compose logs -f
```

### View the Last 100 Log Lines

```bash
sudo docker compose logs --tail=100
```

### View Logs of a Specific Service

```bash
sudo docker compose logs fastapi
```

### Follow Logs of a Specific Service

```bash
sudo docker compose logs -f fastapi
```

### Follow Logs of Multiple Services

```bash
sudo docker compose logs -f fastapi pgvector qdrant
```

### View FastAPI Logs During Startup

```bash
sudo docker compose logs -f --tail=100 fastapi
```

---

## 8. Access Running Containers

Use `docker compose exec` to execute commands inside running containers.

### Access FastAPI Container

```bash
sudo docker compose exec fastapi sh
```

### Access PostgreSQL Container

```bash
sudo docker compose exec pgvector sh
```

### Access PostgreSQL CLI

```bash
sudo docker compose exec pgvector sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

### Access Qdrant Container

```bash
sudo docker compose exec qdrant sh
```

### Access Grafana Container

```bash
sudo docker compose exec grafana sh
```

Exit the container shell:

```bash
exit
```

---

## 9. Monitor Services and Resource Usage

### List Running Containers

```bash
sudo docker compose ps
```

### Show All Containers, Including Stopped Ones

```bash
sudo docker compose ps -a
```

### Display Resource Usage

```bash
sudo docker stats
```

### Display Docker Images

```bash
sudo docker images
```

### Display Docker Volumes

```bash
sudo docker volume ls
```

### Display Docker Networks

```bash
sudo docker network ls
```

### Inspect a Specific Container

```bash
sudo docker inspect fastapi
```

---

## 10. Database and Vector Database Management

### PostgreSQL / PGVector

PostgreSQL is exposed on port `5430` on the host machine.

Connection details are configured through:

`Docker/env/.env.postgres`

Access PostgreSQL from inside its container:

```bash
sudo docker compose exec pgvector sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

### Qdrant

Qdrant exposes:

- REST API: `6333`
- gRPC API: `6334`

Dashboard:

http://localhost:6333/dashboard

### Database Persistence

The following Docker volumes preserve application data:

| Volume | Purpose |
|---|---|
| `pgvector_rag_data` | PostgreSQL data |
| `qdrant_data` | Qdrant storage |
| `prometheus_data` | Prometheus metrics data |
| `grafana_data` | Grafana data |
| `fastapi_data` | FastAPI assets |

These volumes persist even when containers are stopped or removed using `docker compose down`.

---

## 11. Monitoring Configuration

Prometheus configuration is located at:

`Docker/prometheus/prometheus.yaml`

Prometheus collects metrics from the following targets:

| Job | Target | Metrics Path |
|---|---|---|
| FastAPI | `fastapi:8000` | `/metrics_SS5gon1_11` |
| PostgreSQL | `postgres-exporter:9187` | `/metrics` |
| Prometheus | `localhost:9090` | `/metrics` |
| Qdrant | `qdrant:6333` | `/metrics` |
| Node Exporter | `node-exporter:9100` | `/metrics` |

After modifying the Prometheus configuration, restart the service:

```bash
sudo docker compose restart prometheus
```

Alternatively, reload the configuration through Prometheus:

```bash
curl -X POST http://localhost:9090/-/reload
```

This endpoint is enabled through:

`--web.enable-lifecycle`

---

## 12. Remove Containers and Clean Up

### Stop and Remove Containers and Compose Network

```bash
sudo docker compose down
```

This removes containers and the Compose network but preserves named volumes.

### Remove Containers and Recreate Them

```bash
sudo docker compose down
sudo docker compose up -d
```

### Remove Containers, Network, and Persistent Volumes

**Warning:** This command permanently deletes the named Docker volumes associated with this Compose project, including PostgreSQL, Qdrant, Prometheus, and Grafana data.

```bash
sudo docker compose down -v
```

Do not use this command unless you intentionally want to delete the persisted data.

---

## 13. Common Workflows

### Workflow 1: Run the Application for the First Time

```bash
cd Docker
sudo docker compose up -d --build
sudo docker compose ps
```

### Workflow 2: Update Python Application Code

When application source code changes, rebuild the FastAPI image:

```bash
sudo docker compose up -d --build fastapi
```

### Workflow 3: Update Docker Configuration

After modifying Docker Compose configuration:

```bash
sudo docker compose config
sudo docker compose up -d
```

### Workflow 4: Debug FastAPI

```bash
sudo docker compose ps
sudo docker compose logs -f --tail=100 fastapi
```

### Workflow 5: Restart the Entire Application

```bash
sudo docker compose restart
```

### Workflow 6: Rebuild FastAPI Without Cache

```bash
sudo docker compose build --no-cache fastapi
sudo docker compose up -d fastapi
```

---

## 14. Important Notes

- Run Docker Compose commands from the `Docker` directory.
- Use `sudo` when your Docker environment requires elevated permissions.
- FastAPI runs database migrations automatically through `entrypoint.sh` before starting Uvicorn.
- PostgreSQL and Qdrant data are persisted using Docker named volumes.
- Rebuild the FastAPI image after modifying application source code because the Dockerfile copies the source into the image.
- Restart Prometheus after changing its configuration, or use its enabled reload endpoint.
- Use `docker compose logs -f <service_name>` when troubleshooting individual services.
- Avoid `docker compose down -v` unless you intend to delete persistent data.

# Docker Volumes Commands

Docker Volumes are used to persist data generated and used by Docker containers. They allow data to survive container removal or recreation.

## 1. List Volumes

Display all Docker volumes:

```bash
sudo docker volume ls
```

## 2. Inspect a Volume

Display detailed information about a specific volume:

```bash
sudo docker volume inspect <volume_name>
```

Example:

```bash
sudo docker volume inspect Docker_pgvector_rag_data
```

## 3. Create a Volume

Create a new Docker volume:

```bash
sudo docker volume create <volume_name>
```

Example:

```bash
sudo docker volume create my_volume
```

## 4. Remove a Volume

Remove a specific volume:

```bash
sudo docker volume rm <volume_name>
```

**Note:** The volume must not be attached to any container.

## 5. Remove Unused Volumes

Remove all unused Docker volumes:

```bash
sudo docker volume prune
```

Skip the confirmation prompt:

```bash
sudo docker volume prune -f
```

**Warning:** This permanently deletes all unused volumes and their stored data.

## 6. Inspect All Volumes Used by a Container

Display the volumes and mounts attached to a container:

```bash
sudo docker inspect <container_name> --format '{{json .Mounts}}'
```

Example:

```bash
sudo docker inspect pgvector --format '{{json .Mounts}}'
```

## 7. Display Volume Mount Information

Display mount source and destination:

```bash
sudo docker inspect <container_name> --format '{{range .Mounts}}{{println .Name "->" .Destination}}{{end}}'
```

## 8. Backup a Docker Volume

Create a compressed backup of a volume:

```bash
sudo docker run --rm \
  -v <volume_name>:/source:ro \
  -v "$(pwd)":/backup \
  alpine \
  tar -czf /backup/<backup_name>.tar.gz -C /source .
```

Example:

```bash
sudo docker run --rm \
  -v Docker_pgvector_rag_data:/source:ro \
  -v "$(pwd)":/backup \
  alpine \
  tar -czf /backup/pgvector_backup.tar.gz -C /source .
```

## 9. Restore a Docker Volume

Restore a backup into an existing volume:

```bash
sudo docker run --rm \
  -v <volume_name>:/target \
  -v "$(pwd)":/backup \
  alpine \
  tar -xzf /backup/<backup_name>.tar.gz -C /target
```

**Important:** Stop the containers using the volume before restoring data. For PostgreSQL, prefer a database-level backup using `pg_dump` when possible.

## 10. Docker Compose Volumes

List volumes declared in the Compose configuration:

```bash
sudo docker compose config --volumes
```

List volumes associated with the current Compose project:

```bash
sudo docker compose ps -a
```

Stop and remove containers and networks while preserving volumes:

```bash
sudo docker compose down
```

Stop and remove containers, networks, and associated Compose volumes:

```bash
sudo docker compose down -v
```

**Warning:** `docker compose down -v` deletes the Compose-managed volumes and their persistent data.

---

## Project Volumes

The project uses the following named volumes:

| Volume | Purpose |
|---|---|
| `pgvector_rag_data` | PostgreSQL database persistence |
| `qdrant_data` | Qdrant vector database persistence |
| `prometheus_data` | Prometheus metrics and time-series data |
| `grafana_data` | Grafana dashboards and configuration |
| `fastapi_data` | FastAPI application assets |

**Important:** Always verify the actual volume names using `docker volume ls`. Docker Compose may add a project-name prefix to volume names.

# Docker Setup for MiniRAG Application

This directory contains the Docker setup for the MiniRAG application, including all necessary services for development and monitoring.

## Services

- **FastAPI Application**: Main application running on Uvicorn
- **Nginx**: Web server for serving the FastAPI application
- **PostgreSQL (pgvector)**: Vector-enabled database for storing embeddings
- **Postgres-Exporter**: Exports PostgreSQL metrics for Prometheus
- **Qdrant**: Vector database for similarity search
- **Prometheus**: Metrics collection
- **Grafana**: Visualization dashboard for metrics
- **Node-Exporter**: System metrics collection

## Setup Instructions

### 1. Set up environment files

Create your environment files from the examples:

```bash
# Create all required .env files from examples
cd docker/env
cp .env.example.app .env.app
cp .env.example.postgres .env.postgres
cp .env.example.grafana .env.grafana
cp .env.example.postgres-exporter .env.postgres-exporter

# Setup the Alembic configuration for the FastAPI application
cd ..
cd docker/minirag
cp alembic.example.ini alembic.ini

### 2. Start the services

```bash
cd docker
docker compose up --build -d
```

To start only specific services:

```bash
docker compose up -d fastapi nginx pgvector qdrant
```

If you encounter connection issues, you may want to start the database services first and let them initialize before starting the application:

```bash
# Start databases first
docker compose up -d pgvector qdrant postgres-exporter
# Wait for databases to be healthy
sleep 30
# Start the application services
docker compose up fastapi nginx prometheus grafana node-exporter --build -d
```

In case deleting all containers and volumes is necessary, you can run:

```bash
docker compose down -v --remove-orphans
```

### 3. Access the services

- FastAPI Application: http://localhost:8000
- FastAPI Documentation: http://localhost:8000/docs
- Nginx (serving FastAPI): http://localhost
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000
- Qdrant UI: http://localhost:6333/dashboard

## Volume Management

### Managing Docker Volumes

Docker volumes are used to persist data generated by and used by Docker containers. Here are some commands to manage your volumes:

1. **List all volumes**:
   ```bash
   docker volume ls
   ```
2. **Inspect a volume**:
   ```bash
   docker volume inspect <volume_name>
   ```

   - list files in a volume:
   ```bash
   docker run --rm -v <volume_name>:/data busybox ls -l /data
   ```

3. **Remove a volume**:
   ```bash
   docker volume rm <volume_name>
   ```
4. **Prune unused volumes**:
   ```bash
    docker volume prune
    ```

5. **Backup volume for migration**:
   ```bash
    docker run --rm -v <volume_name>:/volume -v $(pwd):/backup alpine tar cvf /backup/backup.tar /volume
    ```

6. **Restore volume from backup**:
   ```bash
    docker run --rm -v <volume_name>:/volume -v $(pwd):/backup alpine sh -c "cd /volume && tar xvf /backup/backup.tar --strip 1"
    ```

7. **Remove all volumes**:
    ```bash
    docker volume rm $(docker volume ls -q)
    ```

**NOTE**: For PostgreSQL specifically, you might want to consider using PostgreSQL's built-in tools like `pg_dump` and `pg_restore` for more reliable backups, especially for live databases.

## Monitoring

### FastAPI Metrics

FastAPI is configured to expose Prometheus metrics at the `/metrics` endpoint. These metrics include:

- Request counts
- Request latencies
- Status codes

Prometheus is configured to scrape these metrics automatically.

### Visualizing Metrics in Grafana

1. Log into Grafana at http://localhost:3000 (default credentials: admin/admin_password)
2. Add Prometheus as a data source (URL: http://prometheus:9090)
3. Import dashboards for FastAPI, PostgreSQL, and Qdrant

#### Dashboards URLs

https://grafana.com/grafana/dashboards/22676-fastapi-observability/?utm_source=chatgpt.com

https://grafana.com/grafana/dashboards/1860-node-exporter-full/?utm_source=chatgpt.com

https://grafana.com/grafana/dashboards/24603-qdrant-prometheus-metrics-only-by-divakar-r/?utm_source=chatgpt.com

https://grafana.com/grafana/dashboards/25393-postgresql/?utm_source=chatgpt.com


## Development Workflow

The FastAPI application is configured with hot-reloading. Any changes to the code in the `src/` directory will automatically reload the application.

## Troubleshooting

### Connection Errors

If you see connection errors when starting the services:

1. **Database Connection Refused**: This often happens when the FastAPI app tries to connect to databases before they're ready.
   ```
   Connection refused: [Errno 111] Connection refused
   ```
   
   Solutions:
   - Start database services first, wait, then start the application
   - Check database logs: `docker compose logs pgvector`
   - Ensure your database credentials in `.env.app` match those in `.env.postgres`

2. **Restart the FastAPI service** after databases are running:
   ```bash
   docker compose restart fastapi
   ```

3. **Check service status**:
   ```bash
   docker compose ps
   ```

4. **View logs** for more details:
   ```bash
   docker compose logs --tail=100 fastapi
   docker compose logs --tail=100 pgvector
   ```
