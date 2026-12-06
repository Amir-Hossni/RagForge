#!/bin/bash

set -e

echo "Running Database migrations..."

cd /app

alembic upgrade head

echo "Database migrations completed successfully."

exec "$@"