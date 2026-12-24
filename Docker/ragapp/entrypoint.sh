#!/bin/bash

set -e

cd /app

# Run migrations only in the FastAPI container to avoid concurrent migration races
if echo "$*" | grep -q "uvicorn"; then
    echo "Running Database migrations..."
    alembic upgrade head
    echo "Database migrations completed successfully."
fi

exec "$@"