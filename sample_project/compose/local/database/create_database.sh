#!/bin/bash
set -euo pipefail

DB_USER="${POSTGRES_USER:-postgres}"
DB_NAME="${POSTGRES_DB:-postgres}"

echo "Checking database '${DB_NAME}'..."

DB_EXISTS=$(psql -v ON_ERROR_STOP=1 --username "${DB_USER}" --dbname postgres -tAc "SELECT 1 FROM pg_database WHERE datname='${DB_NAME}';")
if [ "${DB_EXISTS}" != "1" ]; then
    echo "Creating database '${DB_NAME}'..."
    psql -v ON_ERROR_STOP=1 --username "${DB_USER}" --dbname postgres -c "CREATE DATABASE \"${DB_NAME}\";"
else
    echo "Database '${DB_NAME}' already exists."
fi

echo "Database initialization complete."
