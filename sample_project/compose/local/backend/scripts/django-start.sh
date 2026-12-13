#!/bin/bash

set -o errexit
set -o pipefail
set -o nounset

ENABLE_DEBUGPY=${ENABLE_DEBUGPY:-0}

echo "Collecting static files..."
python sample_project/manage.py collectstatic --noinput

echo "Running Django now..."

if [ "$ENABLE_DEBUGPY" = "1" ]; then
    echo "Starting django service with debugpy..."
    exec python -m debugpy --listen 0.0.0.0:5678 sample_project/manage.py runserver 0.0.0.0:8000
else
    echo "Starting django service..."
    exec python sample_project/manage.py runserver 0.0.0.0:8000
fi
