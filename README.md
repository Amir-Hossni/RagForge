<div align="center">

# **RagForge** 🔍

**A modular Retrieval-Augmented Generation (RAG) backend built with FastAPI.**

![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.141+-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-18_%2B_pgvector-4169E1?logo=postgresql&logoColor=white)
![Qdrant](https://img.shields.io/badge/Vector_DB-Qdrant-DC244C?logo=qdrant&logoColor=white)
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
- [API Documentation](#api-documentation)
- [Supported Vector Databases](#supported-vector-databases)
- [Supported Sources and SSRF Security](#supported-sources-and-ssrf-security)
- [Usage Examples](#usage-examples)
- [Testing](#testing)
- [Troubleshooting](#troubleshooting)
- [License](#license)

---

## Project Overview

**RagForge** is a modular backend service for building Retrieval-Augmented Generation (RAG) pipelines with FastAPI.

Workloads are organized around integer **`project_id`** namespaces. Each project owns a collection of **assets** (uploaded files or web URLs), which are extracted, split into token-bounded **chunks**, persisted in **PostgreSQL**, embedded into dense vectors, indexed into a pluggable **vector database** (**Qdrant** or **pgvector**), and queried to generate grounded answers using a configurable **LLM provider**.

> **Containerized Deployment:** For running RagForge with Docker Compose (FastAPI, Nginx, PostgreSQL/pgvector, Qdrant, Prometheus, Grafana, and exporters), see [`Docker/README.md`](Docker/README.md).

---

## Key Features

- **Project-Scoped Ingestion:** Automatically creates and isolates projects, assets, and chunks by `project_id` in PostgreSQL.
- **Multi-Format File & URL Ingestion:** Supports local `.txt`, `.md`, `.pdf`, and `.epub` uploads as well as public `http`/`https` URLs (HTML, PDF, plain text, Markdown).
- **SSRF-Hardened URL Fetching:** Validates public DNS resolution, rejects non-global/private/loopback/link-local IP ranges, inspects redirect hops manually, and streams responses in memory up to `FILE_MAX_SIZE`.
- **Token-Aware Text Chunking:** Merges extracted pages, splits text using LangChain `RecursiveCharacterTextSplitter.from_tiktoken_encoder` (`cl100k_base`), and preserves page-range metadata (`page`, `start_page`, `end_page`, `pages`).
- **Pluggable LLM & Embedding Providers:** Factory-driven support for **OpenAI**, **Cohere**, **Ollama**, **NVIDIA NIM**, **Google Gemini**, and **Anthropic** (generation only).
- **Dual Vector Database Support:** Switch between **Qdrant** (server or embedded local storage) and **PostgreSQL `pgvector`** (`vector` / `halfvec` columns with HNSW indexing).
- **Localized Prompt Templating:** Uses Python `string.Template` prompt packs (`en` and `ar` locales) with fallback to `DEFAULT_LANGUAGE`.
- **Prometheus HTTP Instrumentation:** Built-in middleware tracking request counts and request durations exposed at `/metrics_SS5gon1_11`.

---

## Architecture Overview

RagForge separates **relational application state** from **vector similarity storage**:

- **PostgreSQL (Relational Application Storage):** Managed with async SQLAlchemy 2.x (`psycopg` v3) and Alembic migrations. Stores:
  - `projects` (`project_id`, `project_uuid`, timestamps)
  - `assets` (`asset_id`, `asset_uuid`, `asset_type` [`file` | `url`], `asset_name`, `asset_size`, `asset_config`, `asset_project_id`)
  - `chunks` (`chunk_id`, `chunk_uuid`, `chunk_text`, `chunk_metadata`, `chunk_order`, `chunk_project_id`, `chunk_asset_id`)
- **Vector Database (Similarity Search Storage):** Managed through `VectorDBInterFace` and `VectorDBProviderFactory`:
  - **Qdrant (`QDRANT`):** Stores vectors and payloads (`text`, `metadata`) in Qdrant collections (either remote/container server via `VECTOR_DB_URL` or local embedded storage under `src/rag_app/assets/db/`).
  - **PostgreSQL pgvector (`PGVECTOR`):** Stores vectors inside dynamic PostgreSQL tables prefixed with `pgvector_` (`id`, `text`, `vector`/`halfvec`, `metadata`, `chunk_id` FK referencing `chunks.chunk_id`).

```mermaid
flowchart LR
    subgraph Client
        U[API Client]
    end

    subgraph FastAPI["RagForge FastAPI App (src/rag_app/main.py)"]
        R1["/api/v1/data/*"]
        R2["/api/v1/nlp/*"]
        DC[DataController & ProcessController]
        NC[NLPController]
        EMB[Embedding Client]
        LLM[Generation Client]
        TPL[TemplateParser]
    end

    subgraph Storage
        FS[(Local Disk<br/>src/rag_app/assets/files)]
        PG[(PostgreSQL<br/>projects / assets / chunks)]
        VDB[(Vector DB<br/>Qdrant or pgvector)]
    end

    U --> R1 --> DC
    DC --> FS
    DC --> PG

    U --> R2 --> NC
    PG --> NC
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
5. Instantiates `app.vectordb_client` (`VECTOR_DB_BACKEND`) and runs `await app.vectordb_client.connect()`.
6. Initializes `app.templateparser` (`PRIMARY_LANGUAGE`, `DEFAULT_LANGUAGE`).

On shutdown, it closes the vector DB connection and disposes of the SQLAlchemy engine.

---

## Application Workflow

1. **Ingest Assets (`data` routes):**
   - **File Upload (`POST /api/v1/data/upload-data/{project_id}`):** `DataController` validates MIME type (`FILE_ALLOWED_TYPES`), non-empty size, and max size (`FILE_MAX_SIZE` MB). The file is streamed via `aiofiles` to `src/rag_app/assets/files/{project_id}/{random_key}_{cleaned_filename}` and recorded in the `assets` table.
   - **URL Registration (`POST /api/v1/data/upload-url/{project_id}`):** `ProcessController.validate_public_url` verifies `http`/`https` and public IP resolution, then registers the URL in `assets` (`asset_type="url"`) if not already present for that project.
2. **Parse & Chunk (`POST /api/v1/data/process/{project_id}`):**
   - Optionally resets the project's vector collection and PostgreSQL chunks when `do_reset=1`.
   - Loads local files in a threadpool (`.txt`/`.md` with UTF-8, `.pdf`/`.epub` with PyMuPDF) or fetches URLs in memory (`trafilatura` for HTML/XHTML, PyMuPDF for PDF, decoded text for `.txt`/`.md`).
   - Splits extracted text using `RecursiveCharacterTextSplitter.from_tiktoken_encoder` (`cl100k_base`) according to `chunk_size` and `overlap_size`.
   - Replaces prior chunks for each re-processed asset and bulk-inserts `DataChunk` records into `chunks`.
3. **Embed & Index (`POST /api/v1/nlp/index/push/{project_id}`):**
   - Creates (or resets when `do_reset=true`) the project's vector collection named `collection_{default_vector_size}_{project_id}` (prefixed with `pgvector_` when using `PGVECTOR`).
   - Pages through `chunks` in PostgreSQL (`page_size=50` in `ChunkModel.get_project_chunks`), embeds texts with `DocumentTypeEnums.DOCUMENT`, and inserts vectors, texts, metadata, and `chunk_id`s into the vector database.
4. **Semantic Search (`POST /api/v1/nlp/index/search/{project_id}`):**
   - Embeds the query text with `DocumentTypeEnums.QUERY` and retrieves the top `limit` matching `RetrievedDocument` entries (`text`, `score`).
5. **RAG Answer Generation (`POST /api/v1/nlp/index/answer/{project_id}`):**
   - Performs semantic search for the top `limit` chunks, renders `system_prompt`, `document_prompt` (per retrieved chunk), and `footer_prompt` via `TemplateParser`, and invokes `generation_client.generate_text(...)`.

---

## Technology Stack

| Layer | Technology | Notes |
|---|---|---|
| **Runtime** | Python `>=3.14` | Specified in `.python-version` and `pyproject.toml` |
| **Web Framework** | FastAPI `>=0.141.1`, Uvicorn `>=0.52.4` | Async REST API with lifespan management |
| **Database & ORM** | PostgreSQL, SQLAlchemy `>=2.1.8`, `psycopg[binary]` `>=3.3.9` | Async engine (`psycopg_async`) + sync migrations (`psycopg`) |
| **Migrations** | Alembic `>=1.20.1` | Schema version control under `alembic/` |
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
│   └── versions/
│       └── 72989f929bc6_create_initial_postgres_tables.py
├── Docker/                               # Containerized deployment (see Docker/README.md)
│   ├── docker-compose.yaml
│   ├── README.md
│   └── ...
├── pyproject.toml                        # Dependencies and uv_build config
├── uv.lock                               # Locked dependency graph
├── README.md
└── src/
    └── rag_app/
        ├── __init__.py
        ├── main.py                       # FastAPI initialization, lifespan, routers, metrics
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
        │   │       └── data_chunk.py     # chunks table + RetrievedDocument schema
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
- **PostgreSQL** (required for application data; must include the **`pgvector`** extension if using `VECTOR_DB_BACKEND=PGVECTOR`)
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

   Edit `.env` with your PostgreSQL credentials, LLM/embedding provider settings, and vector DB configuration.

---

## Environment Configuration

`Settings` (`src/rag_app/helper/config.py`) reads variables from `.env` in the current working directory (`env_ignore_empty=True`).

### Application & File Ingestion

| Variable | Required | Default | Example | Description |
|---|---|---|---|---|
| `APP_NAME` | Yes | — | `"RagForge"` | Application display name |
| `APP_VERSION` | Yes | — | `"0.1"` | Application version string |
| `FILE_ALLOWED_TYPES` | Yes | — | `["text/plain", "application/pdf", "text/markdown", "application/epub+zip"]` | Allowed upload MIME types |
| `FILE_MAX_SIZE` | Yes | — | `10` | Maximum upload / URL response size in MB |
| `FILE_DEFAULT_CHUNK_SIZE` | Yes | — | `512000` | File streaming read buffer size in bytes |
| `URL_REQUEST_TIMEOUT` | No | `15` | `15` | HTTP timeout (seconds) when fetching URLs |
| `URL_MAX_REDIRECTS` | No | `5` | `5` | Maximum redirect hops followed during URL fetch |

### PostgreSQL Database

| Variable | Required | Default | Example | Description |
|---|---|---|---|---|
| `POSTGRES_USERNAME` | Yes | — | `"postgres"` | PostgreSQL username |
| `POSTGRES_PASSWORD` | Yes | — | `"change-me"` | PostgreSQL password |
| `POSTGRES_HOST` | Yes | — | `"localhost"` | PostgreSQL host |
| `POSTGRES_PORT` | Yes | — | `5432` | PostgreSQL port |
| `POSTGRES_MAIN_DATABASE` | Yes | — | `"ragforge"` | Target database name |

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

\* Required at runtime during FastAPI `lifespan` startup.

### Vector Database & Prompt Templates

| Variable | Required | Default | Example | Description |
|---|---|---|---|---|
| `VECTOR_DB_BACKEND` | Yes | `None` | `"QDRANT"` | Vector DB backend: `QDRANT` or `PGVECTOR` |
| `VECTOR_DB_DISTANCE_METRIC` | Yes | `None` | `"cosine"` | Distance metric (`cosine`/`dot` for Qdrant; `cosine`/`l2`/`ip`/`l1`/`dot` for pgvector) |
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

This applies `alembic/versions/72989f929bc6_create_initial_postgres_tables.py`, creating the `projects`, `assets`, and `chunks` tables. If `VECTOR_DB_BACKEND=PGVECTOR`, RagForge executes `CREATE EXTENSION IF NOT EXISTS vector` on startup and creates per-project vector tables dynamically when indexing.

---

## Running the Application Locally

Start the FastAPI development server from the repository root:

```bash
uv run uvicorn rag_app.main:app --reload --host 0.0.0.0 --port 5000
```

Celery (Development Mode)
For development, you can run Celery services manually instead of using Docker:

To Run the Celery worker, you need to run the following command in a separate terminal:

$ python -m celery -A celery_app worker --queues=default,file_processing,data_indexing --loglevel=info
To run the Beat scheduler, you can run the following command in a separate terminal:

$ python -m celery -A celery_app beat --loglevel=info
To Run Flower Dashboard, you can run the following command in a separate terminal:

$ python -m celery -A celery_app flower --conf=flowerconfig.py

Start flower celery development server from the repository root:
```bash
celery -A rag_app.celery_app flower --port5555
```
Or using the FastAPI CLI:

```bash
uv run fastapi dev src/rag_app/main.py
```

Once running:
- **API Base URL:** `http://localhost:8000/api/v1`
- **Swagger UI:** `http://localhost:8000/docs`
- **Prometheus Metrics:** `http://localhost:8000/metrics_SS5gon1_11`

For containerized deployment, refer to [`Docker/README.md`](Docker/README.md).

---

## 🔌 API Reference

> Base URL: `http://localhost:8000/api/v1`

### 🔷 Data Endpoints

#### `POST /api/v1/data/upload/{project_id}`

Upload a file (local) to a project.

| Parameter | Type | Description |
|-----------|------|-------------|
| `project_id` | int | Positive integer, auto-increment PK in `projects` table |
| `file` | UploadFile | File to upload |

**Response:**
```json
{
  "signal": "FILE_UPLOAD_SUCCESS",
  "file_id": "1"
}
```

#### `POST /api/v1/data/upload-url/{project_id}`

Register a public URL as an asset in a project.

| Parameter | Type | Description |
|-----------|------|-------------|
| `project_id` | int | Positive integer |
| `url_request` | URLRequest | `{ "url": "https://example.com" }` |

**Response:**
```json
{
  "signal": "URL_ADDED_SUCCESS",
  "file_id": "1"
}
```

#### `POST /api/v1/data/process/{project_id}`

Process all assets in a project: extract text, chunk, and store.

| Parameter | Type | Description |
|-----------|------|-------------|
| `project_id` | int | Positive integer |
| `process_request` | ProcessRequest | `{ "chunk_size": 100, "overlap_size": 20, "do_reset": 0 }` |

**Response:**
```json
{
  "signal": "PROCESSING_SUCCESS",
  "inserted_chunks": 42,
  "processed_files": 2
}
```

### 🔷 NLP Endpoints

#### `POST /api/v1/nlp/index/push/{project_id}` ⏳ Planned

Index chunks into the vector database.

#### `POST /api/v1/nlp/index/search/{project_id}` ⏳ Planned

Semantic search.

#### `POST /api/v1/nlp/index/answer/{project_id}` ⏳ Planned

RAG answer generation.

### 🔷 Error Signals

| Signal | Meaning |
|--------|---------|
| `FILE_TYPE_NOT_SUPPORTED` | MIME type not allowed |
| `FILE_EMPTY` | File is empty |
| `FILE_SIZE_EXCEEDED` | File exceeds `FILE_MAX_SIZE` |
| `FILE_UPLOADED_SUCCESS` | File successfully uploaded |
| `FILE_UPLOAD_FAILED` | Error while writing file |
| `URL_ADDED_SUCCESS` | URL registered as asset |
| `URL_ALREADY_EXISTS` | URL already registered in project |
| `URL_NOT_ALLOWED` | URL rejected (non-public or unresolvable host) |
| `PROCESSING_SUCCESS` | Chunks created and stored |
| `PROCESSING_FAILED` | No asset could be processed |
| `PROJECT_ID_INVALID` | `project_id` is not a positive integer |
| `NO_FILES_ERROR` | Project has no assets |
| `NOT_FOUND_FILES` | Asset not found |

A Postman collection is available at:  
`src/rag_app/assets/mini-rag-app.postman_collection.json`

---

## 📚 Supported Sources

| Source | Formats | `ProcessController` method | Notes |
|--------|---------|----------------------------|-------|
| Local file | `.txt`, `.md` | `load_text_file` | UTF-8. Extensions are case-insensitive (`.PDF` = `.pdf`) |
| Local file | `.pdf`, `.epub` | `load_pymupdf_file` (PyMuPDF) | One document per page with metadata |
| URL | HTML pages | `load_html_content` (trafilatura) | Main content only (menus, footers, ads removed); title, author, date, site name kept |
| URL | PDF | `load_pdf_content` (PyMuPDF) | Parsed from memory |
| URL | Plain text / Markdown | `load_text_content` | Decoded using response charset |

> **Note:** Some clients upload `.md` files as `application/octet-stream`. Add that MIME type to `FILE_ALLOWED_TYPES` if needed.
> Pages rendered entirely by JavaScript (SPAs) are not supported yet.

---

## 🔒 Security

User-supplied URLs are a common **SSRF** (Server-Side Request Forgery) vector. `ProcessController.validate_public_url` and `fetch_url` apply these protections:

- Only `http` and `https` schemes are accepted.
- The hostname is resolved, and **every** resolved IP must be public. Loopback, private, link-local (including cloud metadata `169.254.169.254`), and reserved ranges are rejected. Tricks like decimal IPs (`http://2130706433`) are also rejected.
- Redirects are followed manually, and **each hop is re-validated**.
- Response size is limited by `FILE_MAX_SIZE` while streaming. Requests are bounded by a timeout.
- **Known limitation:** The connection is not pinned to the validated IP, so a DNS-rebinding attack remains theoretically possible. Pinning the IP in the HTTP transport is planned.

---

## 🗺️ Roadmap

- [x] **Already Implemented:** All 6 LLM providers (`OpenAI`, `Cohere`, `Google`, `NVIDIA`, `Ollama`, `Anthropic`)
- [x] **Already Implemented:** Qdrant vector DB provider
- [x] **Already Implemented:** `/api/v1/data/upload/{project_id}` endpoint
- [x] **Already Implemented:** `/api/v1/data/upload-url/{project_id}` endpoint
- [x] **Already Implemented:** `/api/v1/data/process/{project_id}` endpoint
- [x] **Already Implemented:** `/api/v1/nlp/index/push/{project_id}` endpoint
- [ ] Semantic search endpoint (`/nlp/index/search/{project_id}`)
- [ ] RAG answer generation endpoint (`/nlp/index/answer/{project_id}`)
- [ ] More loaders: DOCX, CSV / JSON, YouTube transcripts, OCR for scanned PDFs
- [ ] Encoding auto-detection for non-UTF-8 text files
- [ ] Pin URL connections to the validated IP (DNS-rebinding protection)
- [ ] Create PostgreSQL indexes once at startup (indexes are currently created only when a collection is first created)
- [ ] Automated tests and CI
- [ ] Dockerfile for the API service

---

## 📜 License

License to be defined.

> This project depends on **PyMuPDF**, which is licensed under **AGPL-3.0** (a commercial license is available from Artifex). Take this into account when choosing a license or deploying the service.

---

<div align="center">

Made by **Amir Hossni**

[![GitHub](https://img.shields.io/badge/GitHub-Amir--Hossni-181717?logo=github)](https://github.com/Amir-Hossni)
[![Python](https://img.shields.io/badge/Python-3.14-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.141-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)

</div>
