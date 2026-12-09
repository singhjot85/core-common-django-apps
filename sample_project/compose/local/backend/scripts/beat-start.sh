#!/bin/bash

set -o errexit
set -o pipefail
set -o nounset

echo "Running Beat now..."

exec celery -A core.apps.scheduling.celery beat --loglevel=info
