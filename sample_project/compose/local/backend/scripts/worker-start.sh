#!/bin/bash

set -o errexit
set -o pipefail
set -o nounset

ENABLE_DEBUGPY=${ENABLE_DEBUGPY:-0}

echo "Running Worker now..."

if [ "$ENABLE_DEBUGPY" = "1" ]; then
    echo "Starting Celery Worker with debugpy and watchmedo auto-reload..."
    exec watchmedo auto-restart \
        --directory=core \
        --directory=sample_project \
        --pattern="*.py" \
        --recursive -- \
        python -m debugpy --listen 0.0.0.0:5678 -m \
        celery -A core.apps.scheduling.celery worker --loglevel=info --concurrency=1 -Q default,scheduled,light,heavy
else
    echo "Starting Celery Worker with watchmedo auto-reload..."
    exec watchmedo auto-restart \
        --directory=core \
        --directory=sample_project \
        --pattern="*.py" \
        --recursive -- \
        celery -A core.apps.scheduling.celery worker --loglevel=info --concurrency=4 -Q default,scheduled,light,heavy
fi
