#!/bin/sh
# Deploy one release of OPDly on its server (D-0019). Run as root, from the
# folder holding this file, compose.yaml and instance.env:
#
#   sh deploy.sh <tag>
#
# The deploy workflow runs it through SSM after pushing the images tagged <tag>.
# It fetches the settings and secrets, pulls the images, migrates the database,
# and restarts the services, then waits until the backend answers.
set -eu

TAG="${1:?Usage: sh deploy.sh <tag>}"
cd "$(dirname "$0")"

# REGISTRY, IMAGES, AWS_REGION, LOG_GROUP, PARAM_PATH, SITE_ADDRESS, ACME_EMAIL.
set -a
. ./instance.env
set +a
export TAG

# The backend's and the extraction service's settings and secrets, from SSM
# Parameter Store, as NAME=value lines. Only root can read the file.
umask 077
aws ssm get-parameters-by-path --region "$AWS_REGION" --path "$PARAM_PATH" \
    --with-decryption --query 'Parameters[*].[Name,Value]' --output text \
  | awk -F '\t' '{ n = split($1, part, "/"); print part[n] "=" $2 }' > app.env.new
if ! grep -q '^DJANGO_SECRET_KEY=' app.env.new || ! grep -q '^DATABASE_URL=' app.env.new; then
  echo "The parameters under $PARAM_PATH are missing DJANGO_SECRET_KEY or DATABASE_URL." >&2
  exit 1
fi
mv app.env.new app.env

aws ecr get-login-password --region "$AWS_REGION" \
  | docker login --username AWS --password-stdin "$REGISTRY"

compose() { docker compose --env-file instance.env "$@"; }

compose pull --quiet
# Migrations run before the new backend starts, with the old one still serving.
compose run --rm --no-deps backend python manage.py migrate --noinput
compose up -d --remove-orphans --wait --wait-timeout 120

# What is running now, for housekeeping.sh.
echo "$TAG" > current-tag
echo "Deployed $TAG:"
compose ps --format '{{.Service}}: {{.Status}}'
docker image prune --force --filter "until=168h" > /dev/null
