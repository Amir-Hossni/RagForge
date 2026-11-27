# Python Base Image
FROM python:3.14-slim

WORKDIR /app


# Install uv
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /bin/


# Python and uv configuration
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONPATH=/app/src




# Copy dependency files
COPY pyproject.toml uv.lock README.md ./


# Install Python dependencies
RUN uv sync --frozen --no-dev --no-install-project


# Copy application source code
COPY src/ ./src/


# Copy Alembic configuration
COPY alembic/ ./alembic/
COPY alembic.ini ./


# Install the project itself
RUN uv sync --frozen --no-dev


# Copy entrypoint
COPY Docker/ragapp/entrypoint.sh /entrypoint.sh

RUN chmod +x /entrypoint.sh


# Activate virtual environment
ENV PATH="/app/.venv/bin:$PATH"


# Entrypoint
ENTRYPOINT ["/entrypoint.sh"]


# Run FastAPI
CMD ["uvicorn", "rag_app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]