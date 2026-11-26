#!/bin/bash

set -e

echo "Running DataBase migration"

exec "$@"

cd /app/models/db_schemes/ragapp/
alembic upgrade head 
cd /app