<div align="center">

# **RagForge**

**A modular Retrieval-Augmented Generation (RAG) backend built with FastAPI, PostgreSQL/pgvector, Qdrant, and Celery.**

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141+-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18_%2B_pgvector-4169E1?logo=postgresql&logoColor=white)
![Qdrant](https://img.shields.io/badge/Vector_DB-Qdrant-DC244C?logo=qdrant&logoColor=white)
![Celery](https://img.shields.io/badge/Celery-5.7+-37814A?logo=celery&logoColor=white)
![uv](https://img.shields.io/badge/Package_Manager-uv-DE5FE9?logo=uv&logoColor=white)

</div>

---

## Table of Contents

- [Project Overview](#project-overview)
- [Key Features](#key-features)
- [Architecture Overview](#architecture-overview)
- [Application Workflow](#application-workflow)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Prerequisites](#prerequisites)
- [Installation and Development Setup](#installation-and-development-setup)
- [Environment Configuration](#environment-configuration)
- [Database Setup and Migrations](#database-setup-and-migrations)
- [Running the Application Locally](#running-the-application-locally)
- [Background Processing](#background-processing)
- [API Reference](#api-reference)
- [Supported Sources & SSRF Security](#supported-sources--ssrf-security)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Project Overview

**RagForge** is a modular backend service for building Retrieval-Augmented Generation (RAG) pipelines with FastAPI.

Workloads are organized around integer **`project_id`** namespaces. Each project owns a collection of **assets** (uploaded files or public web URLs), which are extracted, split into token-bounded **chunks**, persisted in **PostgreSQL**, embedded into dense vectors, indexed into a pluggable **vector database** (**Qdrant** or **pgvector**), and queried to generate grounded answers using a configurable **LLM provider**.

Heavy ingestion and vector-indexing jobs run asynchronously via **Celery** workers backed by **RabbitMQ** (message broker), **Redis** (result backend), **Flower** (monitoring), and PostgreSQL-based **idempotency tracking**.

> **Containerized Deployment:** For running RagForge and its infrastructure services with Docker Compose, see [`Docker/README.md`](Docker/README.md).

---

## Key Features

- **Project-Scoped Ingestion:** Automatically creates and isolates projects, assets, and chunks by `project_id` in PostgreSQL.
- **Multi-Format File & URL Ingestion:** Supports local `.txt`, `.md`, `.pdf`, and `.epub` uploads as well as public `http`/`https` URLs (HTML, PDF, plain text, Markdown).
- **SSRF-Hardened URL Fetching:** Validates public DNS resolution, rejects private/loopback/link-local/reserved IP ranges, inspects redirect hops manually, and streams responses in memory up to `FILE_MAX_SIZE`.
- **Token-Aware Text Chunking:** Merges extracted pages, splits text using LangChain `RecursiveCharacterTextSplitter.from_tiktoken_encoder` (`cl100k_base`), and preserves page-range metadata (`page`, `start_page`, `end_page`, `pages`).
- **Asynchronous Task Queue (Celery):** Offloads file processing, vector indexing, and chained `process-and-push` workflows to dedicated Celery queues (`file_processing`, `data_indexing`, `default`) with RabbitMQ and Redis, plus periodic cleanup via Celery Beat.
- **Idempotent Task Execution:** `IdempotencyManager` uses PostgreSQL transaction-level advisory locks (`pg_advisory_xact_lock`) and the `celery_task_executions` table (keyed by task name, SHA-256 argument hash, and Celery task ID) to prevent duplicate execution and recover stale/timed-out tasks.
- **Pluggable LLM & Embedding Providers:** Factory-driven support for **OpenAI**, **Cohere**, **Ollama**, **NVIDIA NIM**, **Google Gemini**, and **Anthropic** (generation only).
- **Dual Vector Database Support:** Switch between **Qdrant** (server or embedded local storage) and **PostgreSQL `pgvector`** (`vector` / `halfvec` columns with HNSW/IVFFlat indexing).
- **Localized Prompt Templating:** Uses Python `string.Template` prompt packs (`en` and `ar` locales) with fallback to `DEFAULT_LANGUAGE`.
- **Prometheus HTTP Instrumentation:** Built-in middleware tracking HTTP request counts and request durations exposed at `/metrics_SS5gon1_11`.

---

## Architecture Overview

RagForge separates **relational application state**, **asynchronous task orchestration**, and **vector similarity storage**:

- **PostgreSQL (Relational Application Storage):** Managed with async SQLAlchemy 2.x (`psycopg` v3) and Alembic migrations. Stores:
  - `projects` (`project_id`, `project_uuid`, timestamps)
  - `assets` (`asset_id`, `asset_uuid`, `asset_type` [`file` | `url`], `asset_name`, `asset_size`, `asset_config`, `asset_project_id`)
  - `chunks` (`chunk_id`, `chunk_uuid`, `chunk_text`, `chunk_metadata`, `chunk_order`, `chunk_project_id`, `chunk_asset_id`)
  - `celery_task_executions` (`execution_id`, `task_name`, `task_args_hash`, `celery_task_id`, `status`, `task_args`, `result`, timestamps)
- **Celery + RabbitMQ + Redis (Background Processing):**
  - `file_processing` queue: `tasks.file_processing.process_project_files`, `tasks.process_workflow.process_and_push_workflow`
  - `data_indexing` queue: `tasks.data_indexing.index_data_content`
  - `default` queue: `tasks.maintenance.clean_celery_executions_table` (scheduled every 10s via Celery Beat)
- **Vector Database (Similarity Search Storage):** Managed through `VectorDBInterFace` and `VectorDBProviderFactory`:
  - **Qdrant (`QDRANT`):** Stores vectors and payloads (`text`, `metadata`) in Qdrant collections (remote server via `VECTOR_DB_URL` or local embedded storage under `src/rag_app/assets/db/`).
  - **PostgreSQL pgvector (`PGVECTOR`):** Stores vectors inside dynamic PostgreSQL tables prefixed with `pgvector_` (`id`, `text`, `vector`/`halfvec`, `metadata`, `chunk_id` FK referencing `chunks.chunk_id`).

```mermaid
flowchart LR
    subgraph Client
        U[API Client]
    end

    subgraph FastAPI["FastAPI App (src/rag_app/main.py)"]
        R1["/api/v1/data/*"]
        R2["/api/v1/nlp/*"]
        DC[DataController]
        NC[NLPController]
        EMB[Embedding Client]
        LLM[Generation Client]
        TPL[TemplateParser]
    end

    subgraph Queue["Celery + RabbitMQ + Redis"]
        RMQ[(RabbitMQ Broker)]
        RED[(Redis Backend)]
        W["Celery Workers<br/>file_processing | data_indexing | default"]
    end

    subgraph Storage
        FS[(Local Disk<br/>src/rag_app/assets/files)]
        PG[(PostgreSQL<br/>projects / assets / chunks / executions)]
        VDB[(Vector DB<br/>Qdrant or pgvector)]
    end

    U --> R1 --> DC --> FS
    DC --> PG
    R1 -->|delay| RMQ --> W
    R2 -->|delay| RMQ
    W --> RED
    W --> PG
    W --> EMB --> VDB

    U --> R2 --> NC
    NC --> EMB --> VDB
    NC --> VDB
    NC --> TPL --> LLM --> U
```

### Startup Lifespan (`src/rag_app/main.py`)

On application startup, the FastAPI `lifespan` manager:
1. Loads `Settings` from `.env` via `get_settings()`.
2. Creates the async SQLAlchemy engine (`POSTGRES_ASYNC_URL`) and `AsyncSession` factory (`app.db_client`).
3. Instantiates `app.generation_client` (`GENERATION_BACKEND`) and sets `GENERATION_MODEL_ID`.
4. Instantiates `app.embedding_client` (`EMBEDDING_BACKEND`) and sets `EMBEDDING_MODEL_ID` and `EMBEDDING_MODEL_SIZE`.
5. Instantiates `app.vectordb_client` (`VECTOR_DB_BACKEND`) with `db_client=app.db_client` and runs `await app.vectordb_client.connect()`.
6. Initializes `app.templateparser` (`PRIMARY_LANGUAGE`, `DEFAULT_LANGUAGE`).

On shutdown, it disposes `app.db_engine` and then awaits `app.vectordb_client.disconnect()`.

---

## Application Workflow

1. **Ingest Assets (`data` routes):**
   - **File Upload (`POST /api/v1/data/upload-data/{project_id}`):** `DataController` validates MIME type (`FILE_ALLOWED_TYPES`), non-empty size, and max size (`FILE_MAX_SIZE` MB). The file is streamed via `aiofiles` to `src/rag_app/assets/files/{project_id}/{random_key}_{cleaned_filename}` and recorded in the `assets` table.
   - **URL Registration (`POST /api/v1/data/upload-url/{project_id}`):** `ProcessController.validate_public_url` verifies `http`/`https` and public IP resolution, then registers the URL in `assets` (`asset_type="url"`, `asset_size=0`) if not already present for that project.
2. **Parse & Chunk (`POST /api/v1/data/process/{project_id}`):**
   - Enqueues `tasks.file_processing.process_project_files` on the `file_processing` Celery queue and returns `task_id`.
   - The worker checks idempotency via `IdempotencyManager`, acquires a per-project PostgreSQL advisory lock (`project_advisory_lock`), optionally resets the project's vector collection and chunks (`do_reset=1`), loads files/URLs, splits text into token-aware chunks, replaces prior chunks for each re-processed asset, and bulk-inserts `DataChunk` records into `chunks`.
3. **Embed & Index (`POST /api/v1/nlp/index/push/{project_id}`):**
   - Enqueues `tasks.data_indexing.index_data_content` on the `data_indexing` Celery queue and returns `202 Accepted` with `task_id`.
   - The worker acquires `project_advisory_lock`, creates (or resets when `do_reset=true`) the project's vector collection named `collection_{project_id}` (prefixed with `pgvector_` internally when using `PGVECTOR`), pages through `chunks` in PostgreSQL, embeds texts with `DocumentTypeEnums.DOCUMENT`, and inserts vectors into Qdrant or pgvector.
4. **Combined Process & Push (`POST /api/v1/data/process-and-push/{project_id}`):**
   - Enqueues `tasks.process_workflow.process_and_push_workflow`, which chains `process_project_files` directly into `push_after_process_task`.
5. **Semantic Search (`POST /api/v1/nlp/index/search/{project_id}`):**
   - Embeds the query text with `DocumentTypeEnums.QUERY` and retrieves the top `limit` matching `RetrievedDocument` entries (`text`, `score`).
6. **RAG Answer Generation (`POST /api/v1/nlp/index/answer/{project_id}`):**
   - Performs semantic search for the top `limit` chunks, renders `system_prompt`, `document_prompt` (per retrieved chunk), and `footer_prompt` via `TemplateParser`, and invokes `generation_client.generate_text(...)`.

---

## Technology Stack

| Layer | Technology | Notes |
|---|---|---|
| **Runtime** | Python `>=3.14` | Specified in `.python-version` and `pyproject.toml` |
| **Web Framework** | FastAPI `>=0.141.1`, Uvicorn `>=0.52.4` | Async REST API with lifespan management |
| **Database & ORM** | PostgreSQL, SQLAlchemy `[asyncio] >=2.1.8`, `psycopg[binary] >=3.3.9` | Async engine (`psycopg_async`) + sync migrations (`psycopg`) |
| **Migrations** | Alembic `>=1.20.1` | Schema version control under `alembic/` |
| **Task Queue** | Celery `>=5.7.0`, Kombu `>=5.7.0`, Billiard `>=4.3.2`, Vine `>=5.1.0`, Flower `>=2.2.0` | Broker: RabbitMQ; Result backend: Redis |
| **Vector Stores** | Qdrant (`qdrant-client>=1.19.1`), pgvector (`pgvector>=0.5.1`) | Selected via `VECTOR_DB_BACKEND` |
| **LLM & Embeddings** | `openai`, `cohere`, `ollama`, `google-genai`, `anthropic` | NVIDIA NIM uses `openai.AsyncOpenAI` with custom `base_url` |
| **Document Parsing** | `pymupdf>=1.28.2`, `trafilatura>=2.0.0`, `httpx>=0.28.1` | PDF, EPUB, HTML, plain text, Markdown |
| **Text Splitting** | `langchain-text-splitters>=1.1.2`, `tiktoken>=0.14.0` | `cl100k_base` token-based splitting |
| **Metrics** | `prometheus-client>=0.26.0`, `starlette-exporter>=0.24.0` | HTTP request counter & latency histogram |
| **Config & Validation** | `pydantic>=2.13.4`, `pydantic-settings>=2.15.0` | `.env`-backed settings |
| **Package Manager** | `uv` (`uv_build`) | Lockfile: `uv.lock` |

---

## Project Structure

```text
Mini_Rag/
├── .env.example                          # Root environment configuration template
├── .python-version                       # Python 3.14
├── alembic.ini.example                   # Alembic configuration template
├── alembic/
│   ├── env.py                            # Loads POSTGRES_SYNC_URL from Settings
│   ├── script.py.mako
│   └── versions/                         # PostgreSQL + Celery execution table migrations
├── Docker/                               # Containerized deployment (see Docker/README.md)
│   ├── docker-compose.yaml
│   ├── README.md
│   ├── env/                              # Service .env.example.* templates
│   ├── nginx/nginx.conf
│   ├── prometheus/prometheus.yaml
│   ├── rabbitmq/rabbitmq.conf
│   └── ragapp/                           # Dockerfile & entrypoint.sh
├── pyproject.toml                        # Dependencies and uv_build config
├── uv.lock                               # Locked dependency graph
├── README.md
└── src/
    └── rag_app/
        ├── __init__.py
        ├── main.py                       # FastAPI initialization, lifespan, routers, metrics
        ├── celery_app.py                 # Celery app, queues, Beat schedule, worker setup utils
        ├── flowerconfig.py               # Flower monitoring config (port 5555, basic_auth)
        ├── helper/
        │   ├── __init__.py
        │   └── config.py                 # Pydantic Settings class
        ├── controllers/
        │   ├── __init__.py
        │   ├── BaseController.py         # Base asset/db directory helpers
        │   ├── ProjectController.py      # Project directory management
        │   ├── DataController.py         # Upload validation & unique filename generation
        │   ├── ProcessController.py      # File/URL loading, SSRF checks, text splitting
        │   └── NlpController.py          # Vector indexing, search, and RAG prompting
        ├── routes/
        │   ├── __init__.py
        │   ├── base.py                   # GET /api/v1/
        │   ├── data.py                   # /api/v1/data/*
        │   ├── nlp.py                    # /api/v1/nlp/*
        │   └── schemes/
        │       ├── __init__.py
        │       ├── data.py               # ProcessRequest, URLRequest
        │       └── nlp.py                # PushRequest, SearchRequest
        ├── tasks/
        │   ├── __init__.py
        │   ├── file_processing.py        # process_project_files task (idempotent)
        │   ├── data_indexing.py          # index_data_content task
        │   ├── process_workflow.py       # process_and_push_workflow & push_after_process_task
        │   └── maintenance.py            # clean_celery_executions_table (Celery Beat)
        ├── models/
        │   ├── __init__.py
        │   ├── BaseDataModel.py
        │   ├── ProjectModel.py
        │   ├── AssetModel.py
        │   ├── ChunkModel.py
        │   ├── db_schemes/
        │   │   ├── __init__.py
        │   │   └── RagApp/schemes/
        │   │       ├── rag_base.py       # SQLAlchemy DeclarativeBase
        │   │       ├── project.py        # projects table
        │   │       ├── asset.py          # assets table
        │   │       ├── data_chunk.py     # chunks table + RetrievedDocument schema
        │   │       └── celery_task_execution.py # celery_task_executions table
        │   └── enums/
        │       ├── AssetTypeEnum.py
        │       ├── ContentTypeEnum.py
        │       ├── DataBaseEnum.py
        │       ├── ProcessingEnum.py
        │       └── ResponseEnum.py       # API response signal strings
        ├── stores/
        │   ├── llm/
        │   │   ├── LLMinterface.py       # Abstract provider interface & batching
        │   │   ├── LLMProviderFactory.py # Provider factory
        │   │   ├── LLMEnums.py
        │   │   ├── LLMErrors.py
        │   │   ├── providers/
        │   │   │   ├── OpenAiProvider.py
        │   │   │   ├── CohereProvider.py
        │   │   │   ├── OllamaProvider.py
        │   │   │   ├── NvidiaProvider.py
        │   │   │   ├── AnthropicProvider.py
        │   │   │   └── GoogleProvider.py
        │   │   └── templates/
        │   │       ├── template_parser.py
        │   │       └── locales/
        │   │           ├── en/rag.py
        │   │           └── ar/rag.py
        │   └── vectorDB/
        │       ├── VectorDBInterFace.py
        │       ├── VectorDBProviderFactory.py
        │       ├── VectorDBEnums.py
        │       └── providers/
        │           ├── QdrantDBProvider.py
        │           └── PGVectorProvider.py
        ├── utils/
        │   ├── __init__.py
        │   ├── idempotency_manager.py    # Advisory-lock idempotency & execution tracking
        │   └── metrics.py                # Prometheus middleware & /metrics_SS5gon1_11
        └── assets/
            ├── files/                    # Uploaded project files (runtime)
            ├── db/                       # Local embedded Qdrant storage (runtime)
            └── mini-rag-app.postman_collection.json
```

---

## Prerequisites

- **Python 3.14** (matches `.python-version`)
- **[`uv`](https://docs.astral.sh/uv/)** package and project manager
- **PostgreSQL** (required for application data and task execution tracking; must include the **`pgvector`** extension if using `VECTOR_DB_BACKEND=PGVECTOR`)
- **RabbitMQ & Redis** (required for Celery background tasks; both are provided in `Docker/docker-compose.yaml`)
- **Qdrant** (optional server if `VECTOR_DB_URL` is set; otherwise Qdrant runs in embedded local storage mode using `VECTOR_DB_PATH`)
- At least one configured **LLM/Embedding backend** (API key for cloud providers or a running local Ollama instance)

---

## Installation and Development Setup

1. **Clone the repository and enter the project directory:**

   ```bash
   git clone https://github.com/Amir-Hossni/RagForge.git
   cd Mini_Rag
   ```

2. **Install dependencies with `uv`:**

   `pyproject.toml` and `uv.lock` manage all dependencies (there is no `requirements.txt`).

   ```bash
   uv sync
   ```

3. **Create configuration files from templates:**

   ```bash
   cp .env.example .env
   cp alembic.ini.example alembic.ini
   ```

   Edit `.env` with your PostgreSQL credentials, RabbitMQ/Redis URLs, LLM/embedding provider settings, and vector DB configuration.

---

## Environment Configuration

`Settings` (`src/rag_app/helper/config.py`) reads variables from `.env` in the current working directory (`env_ignore_empty=True`).

### Application & File Ingestion

| Variable | Required | Default | Example | Description |
|---|---|---|---|---|
| `APP_NAME` | Yes | — | `"RagLoom"` | Application display name |
| `APP_VERSION` | Yes | — | `"0.1"` | Application version string |
| `FILE_ALLOWED_TYPES` | Yes | — | `["text/plain", "application/pdf", "text/markdown", "application/epub+zip"]` | Allowed upload MIME types |
| `FILE_MAX_SIZE` | Yes | — | `10` | Maximum upload / URL response size in MB |
| `FILE_DEFAULT_CHUNK_SIZE` | Yes | — | `512000` | File streaming read buffer size in bytes |
| `URL_REQUEST_TIMEOUT` | No | `15` | `15` | HTTP timeout (seconds) when fetching URLs |
| `URL_MAX_REDIRECTS` | No | `5` | `5` | Maximum redirect hops followed during URL fetch |

### PostgreSQL Database

| Variable | Required | Default | Example | Description |
|---|---|---|---|---|
| `POSTGRES_USERNAME` | Yes | — | `"Admin"` | PostgreSQL username |
| `POSTGRES_PASSWORD` | Yes | — | `"change-me"` | PostgreSQL password |
| `POSTGRES_HOST` | Yes | — | `"localhost"` | PostgreSQL host |
| `POSTGRES_PORT` | Yes | — | `5432` | PostgreSQL port (`5430` when connecting to Docker host-mapped port) |
| `POSTGRES_MAIN_DATABASE` | Yes | — | `"RagApp"` | Target database name |

### Celery Task Queue & Flower

| Variable | Required | Default | Example | Description |
|---|---|---|---|---|
| `CELERY_BROKER_URL` | Yes (for Celery) | `None` | `"amqp://user:pass@localhost:5672/vhost"` | RabbitMQ AMQP broker URL |
| `CELERY_RESULT_BACKEND` | Yes (for Celery) | `None` | `"redis://:pass@localhost:6379/0"` | Redis result backend URL |
| `CELERY_TASK_SERIALIZER` | No | `"json"` | `"json"` | Celery task & result serializer |
| `CELERY_TASK_TIME_LIMIT` | No | `600` | `600` | Task hard time limit (seconds) |
| `CELERY_TASK_ACKS_LATE` | No | `False` | `false` | Acknowledge tasks after completion |
| `CELERY_WORKER_CONCURRENCY` | No | `2` | `2` | Worker concurrency |
| `CELERY_FLOWER_PASSWORD` | If using Flower | `None` | `"change-me"` | Password for Flower `admin` basic auth (`src/rag_app/flowerconfig.py`) |

### LLM & Embedding Providers

Provider names are case-insensitive (`OPENAI`, `COHERE`, `OLLAMA`, `NVIDIA`, `ANTHROPIC`, `GOOGLE`).

| Variable | Required | Default | Example | Description |
|---|---|---|---|---|
| `GENERATION_BACKEND` | Yes* | `None` | `"OPENAI"` | Generation provider (`OPENAI`, `COHERE`, `OLLAMA`, `NVIDIA`, `ANTHROPIC`, `GOOGLE`) |
| `EMBEDDING_BACKEND` | Yes* | `None` | `"COHERE"` | Embedding provider (`OPENAI`, `COHERE`, `OLLAMA`, `NVIDIA`, `GOOGLE`; Anthropic has no embeddings API) |
| `GENERATION_MODEL_ID` | Yes* | `None` | `"gpt-4o-mini"` | Model ID passed to `set_generation_model` |
| `EMBEDDING_MODEL_ID` | Yes* | `None` | `"embed-english-v3.0"` | Model ID passed to `set_embedding_model` |
| `EMBEDDING_MODEL_SIZE` | Yes* | `None` | `1024` | Expected embedding vector dimension |
| `OPENAI_API_KEY` | If OpenAI | `None` | `"sk-..."` | OpenAI API key |
| `OPENAI_API_URL` | No | `None` | `""` | Optional custom OpenAI-compatible base URL |
| `COHERE_API_KEY` | If Cohere | `None` | `"..."` | Cohere API key |
| `ANTHROPIC_API_KEY` | If Anthropic | `None` | `"sk-ant-..."` | Anthropic API key (generation only) |
| `GOOGLE_API_KEY` | If Google | `None` | `"..."` | Google Gemini API key |
| `NVIDIA_API_KEY` | If NVIDIA | `None` | `"nvapi-..."` | NVIDIA NIM API key |
| `NVIDIA_API_URL` | No | `None` | `"https://integrate.api.nvidia.com/v1"` | Optional NVIDIA NIM base URL |
| `OLLAMA_API_URL` | If Ollama | `None` | `"http://localhost:11434"` | Ollama server URL |
| `INPUT_DEFAULT_MAX_CHARACTERS` | No | `None` | `1024` | Max characters per text sent for embedding (generation prompts are not truncated) |
| `GENERATION_DEFAULT_MAX_TOKENS` | No | `None` | `200` | Default max output tokens for generation |
| `GENERATION_DEFAULT_TEMPERATURE` | No | `None` | `0.7` | Default sampling temperature |
| `GENERATION_DEFAULT_THINK` | No | `None` | `true` | Defined in `Settings`; currently commented out in `LLMProviderFactory` |

\* Required at runtime during FastAPI `lifespan` startup and Celery worker setup.

### Vector Database & Prompt Templates

| Variable | Required | Default | Example | Description |
|---|---|---|---|---|
| `VECTOR_DB_BACKEND` | Yes | `None` | `"QDRANT"` | Vector DB backend: `QDRANT` or `PGVECTOR` |
| `VECTOR_DB_DISTANCE_METRIC` | Yes | `None` | `"cosine"` | Distance metric (`cosine`/`dot` for Qdrant; `cosine`/`l2`/`ip`/`inner_product`/`l1`/`vector_*_ops` for pgvector) |
| `VECTOR_DB_PATH` | If Qdrant embedded | `None` | `"qdrant_db"` | Subdirectory under `src/rag_app/assets/db/` for embedded Qdrant |
| `VECTOR_DB_URL` | No | `None` | `"http://localhost:6333"` | Qdrant server URL; if unset/empty, Qdrant opens local embedded storage |
| `VECTOR_DB_API_KEY` | No | `None` | `""` | Optional Qdrant API key |
| `VECTOR_DB_TIMEOUT` | No | `1000` | `30` | Qdrant client timeout (seconds) |
| `VECTOR_DB_PGVEC_STORAGE_TYPE` | No | `None` (`"vector"` in provider) | `"vector"` | pgvector column type: `vector` or `halfvec` |
| `VECTOR_DB_PGVEC_INDEX_THRESHOLD` | No | `None` (`100` in factory) | `1000` | Minimum row count before pgvector builds an HNSW index |
| `PRIMARY_LANGUAGE` | No | `"en"` | `"en"` | Primary prompt locale (`en`, `ar`) |
| `DEFAULT_LANGUAGE` | No | `"en"` | `"en"` | Fallback prompt locale |

---

## Database Setup and Migrations

Ensure PostgreSQL is running and the database named in `POSTGRES_MAIN_DATABASE` exists. Alembic (`alembic/env.py`) reads `POSTGRES_SYNC_URL` dynamically from `.env` via `get_settings()`.

Run migrations from the repository root:

```bash
uv run alembic upgrade head
```

This creates the `projects`, `assets`, `chunks`, and `celery_task_executions` tables. If `VECTOR_DB_BACKEND=PGVECTOR`, RagForge executes `CREATE EXTENSION IF NOT EXISTS vector` on startup and creates per-project vector tables dynamically when indexing.

---

## Running the Application Locally

1. **Start the FastAPI development server** from the repository root:

   ```bash
   uv run uvicorn rag_app.main:app --reload --host 0.0.0.0 --port 8000
   ```

2. **Start a Celery worker** (consumes `default`, `file_processing`, and `data_indexing` queues):

   ```bash
   uv run celery -A rag_app.celery_app:celery_app worker -Q default,file_processing,data_indexing -l info
   ```

3. **Start Celery Beat** (for periodic `clean_celery_executions_table` maintenance):

   ```bash
   uv run celery -A rag_app.celery_app:celery_app beat -l info
   ```

4. **Start Flower** (optional Celery monitoring UI on port `5555`):

   ```bash
   uv run celery -A rag_app.celery_app:celery_app flower --conf=src/rag_app/flowerconfig.py
   ```

Once running:
- **API Base URL:** `http://localhost:8000/api/v1`
- **Swagger UI:** `http://localhost:8000/docs`
- **Prometheus Metrics:** `http://localhost:8000/metrics_SS5gon1_11`
- **Flower UI:** `http://localhost:5555`

For containerized infrastructure and deployment, refer to [`Docker/README.md`](Docker/README.md).

---

## Background Processing

Celery (`src/rag_app/celery_app.py`) uses **RabbitMQ** as the message broker and **Redis** as the result backend (`result_expires=3600`, `UTC` timezone, `autoretry_for=(Exception,)` with `max_retries=3` and `countdown=60` on tasks).

### Queues & Tasks

| Task Name | Queue | Module | Purpose |
|---|---|---|---|
| `tasks.file_processing.process_project_files` | `file_processing` | `src/rag_app/tasks/file_processing.py` | Idempotent file/URL parsing and chunk persistence |
| `tasks.process_workflow.process_and_push_workflow` | `file_processing` | `src/rag_app/tasks/process_workflow.py` | Chains `process_project_files` into `push_after_process_task` |
| `tasks.process_workflow.push_after_process_task` | `data_indexing` | `src/rag_app/tasks/process_workflow.py` | Indexes chunks produced by `process_project_files` |
| `tasks.data_indexing.index_data_content` | `data_indexing` | `src/rag_app/tasks/data_indexing.py` | Embeds project chunks and inserts into the vector DB |
| `tasks.maintenance.clean_celery_executions_table` | `default` | `src/rag_app/tasks/maintenance.py` | Deletes completed `celery_task_executions` records older than 24h (`86400s`) |

### Concurrency, Locking & Idempotency

- **Per-Project Advisory Locks:** `project_advisory_lock(db_engine, project_id)` (`pg_advisory_lock(hashtextextended(...))`) serializes concurrent processing and indexing tasks targeting the same `project_id`.
- **Idempotency Tracking:** `IdempotencyManager` (`src/rag_app/utils/idempotency_manager.py`) acquires a transaction-level advisory lock (`pg_advisory_xact_lock`) and records task executions in `celery_task_executions`, skipping already-succeeded or active tasks and allowing re-execution after failure or timeout (`CELERY_TASK_TIME_LIMIT + 60` seconds).
- **Beat Schedule:** `cleanup-old-task-records` runs `tasks.maintenance.clean_celery_executions_table` every `10` seconds.

---

## API Reference

> Base URL: `http://localhost:8000/api/v1`

### Health / Base

#### `GET /api/v1/`
Returns `{"app_name": ..., "app_version": ...}`.

### Data Endpoints (`/api/v1/data`)

#### `POST /api/v1/data/upload-data/{project_id}`
Upload a local file (`multipart/form-data` field `file`) to a project.

```json
{
  "signal": "file_upload_success",
  "file_id": "1"
}
```

#### `POST /api/v1/data/upload-url/{project_id}`
Register a public URL (`{ "url": "https://example.com" }`) as an asset in a project.

```json
{
  "signal": "url_added_success",
  "file_id": "1"
}
```

#### `POST /api/v1/data/process/{project_id}`
Enqueue asynchronous chunking for a single asset (`file_id`) or all assets in a project (`ProcessRequest`: `{"file_id": null, "chunk_size": 100, "overlap_size": 20, "do_reset": 0}`).

```json
{
  "signal": "processing_success",
  "task_id": "<celery-task-id>"
}
```

#### `POST /api/v1/data/process-and-push/{project_id}`
Enqueue a chained Celery workflow that processes project assets and immediately indexes the resulting chunks into the vector database.

```json
{
  "signal": "process_and_push_workflow_ready",
  "workflow_task_id": "<celery-workflow-id>"
}
```

### NLP & Vector Index Endpoints (`/api/v1/nlp`)

#### `POST /api/v1/nlp/index/push/{project_id}`
Enqueue asynchronous embedding and vector indexing (`PushRequest`: `{"do_reset": false}`). Returns `202 Accepted`:

```json
{
  "signal": "data_push_indexing_ready",
  "task_id": "<celery-task-id>"
}
```

#### `GET /api/v1/nlp/index/info/{project_id}`
Retrieve collection metadata / record count for the project's vector collection.

```json
{
  "signal": "vectordb_collection_retrived",
  "collection_info": { ... }
}
```

#### `POST /api/v1/nlp/index/search/{project_id}`
Run semantic vector search (`SearchRequest`: `{"text": "...", "limit": 5}`).

```json
{
  "signal": "vectordb_search_success",
  "results": [
    { "text": "...", "score": 0.87 }
  ]
}
```

#### `POST /api/v1/nlp/index/answer/{project_id}`
Retrieve relevant chunks and generate a grounded RAG answer (`SearchRequest`: `{"text": "...", "limit": 5}`).

```json
{
  "signal": "rag_answer_success",
  "answer": "...",
  "full_prompt": "...",
  "chat_history": [...]
}
```

A Postman collection is available at [`src/rag_app/assets/mini-rag-app.postman_collection.json`](src/rag_app/assets/mini-rag-app.postman_collection.json).

---

## Supported Sources & SSRF Security

| Source | Formats | `ProcessController` Method | Notes |
|---|---|---|---|
| Local file | `.txt`, `.md` | `load_text_file` | UTF-8; extensions are case-insensitive |
| Local file | `.pdf`, `.epub` | `load_pymupdf_file` (PyMuPDF) | One document per page with page metadata |
| URL | HTML pages | `load_html_content` (trafilatura) | Extracts main article content and metadata |
| URL | PDF | `load_pdf_content` (PyMuPDF) | Parsed in memory |
| URL | Plain text / Markdown | `load_text_content` | Decoded using response charset |

`ProcessController.validate_public_url` and `fetch_url` restrict URLs to `http`/`https`, resolve DNS and reject any non-global/private/loopback/link-local IP addresses, manually re-validate every redirect hop, and cap streamed downloads at `FILE_MAX_SIZE`.

---

## Troubleshooting

- **Embedded Qdrant storage lock error (`Could not open the Qdrant storage folder`):** Local embedded Qdrant (`VECTOR_DB_URL` unset) holds an exclusive file lock and only allows one process at a time. When running both FastAPI and Celery workers simultaneously, run a Qdrant server and set `VECTOR_DB_URL` (e.g., `http://localhost:6333`) in `.env`.
- **Flower fails at startup (`KeyError: 'CELERY_FLOWER_PASSWORD'`):** `src/rag_app/flowerconfig.py` reads `CELERY_FLOWER_PASSWORD` from `.env` in the current working directory. Ensure `CELERY_FLOWER_PASSWORD` is defined in `.env` before starting Flower.
- **Unsupported LLM or Vector DB backend at startup:** FastAPI's `lifespan` and Celery's `get_setup_utils()` validate `GENERATION_BACKEND`, `EMBEDDING_BACKEND`, their API keys, and `VECTOR_DB_BACKEND` eagerly on startup. Verify all required provider variables in `.env` are non-empty.

---

## License

License to be defined.

> This project depends on **PyMuPDF**, which is licensed under **AGPL-3.0** (a commercial license is available from Artifex).
