#!/bin/sh
# Hourly upkeep on the server, run by the opdly-housekeeping timer (infra/):
# - uploads abandoned for a day are deleted, with their files (D-0017)
# - activity log entries still waiting in PostgreSQL are sent to DynamoDB (D-0018)
set -eu
cd "$(dirname "$0")"
[ -f current-tag ] || exit 0
set -a
. ./instance.env
set +a
TAG="$(cat current-tag)"
export TAG
docker compose --env-file instance.env exec -T backend python manage.py clean_pending_scans
docker compose --env-file instance.env exec -T backend python manage.py send_activity
