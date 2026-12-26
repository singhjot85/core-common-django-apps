#!/bin/bash

set -o errexit
set -o pipefail
set -o nounset

echo "Running Beat now..."

rm -f /tmp/celerybeat.pid
exec celery -A core.apps.scheduling.celery beat --loglevel=info --pidfile=/tmp/celerybeat.pid
