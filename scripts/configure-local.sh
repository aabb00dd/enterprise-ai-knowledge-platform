#!/usr/bin/env bash
set -euo pipefail

usage() {
  printf 'Usage: %s [--demo]\n' "$0"
}

case "${1:-}" in
  '') demo=false ;;
  --demo) demo=true ;;
  -h|--help) usage; exit 0 ;;
  *) usage >&2; exit 64 ;;
esac
if (( $# > 1 )); then
  usage >&2
  exit 64
fi

cd -- "$(dirname -- "$0")/.."
if [[ -e .env || -L .env ]]; then
  printf '%s\n' 'Keeping the existing .env file.' >&2
  exit 0
fi

umask 077
postgres_password=$(openssl rand -hex 24)
redis_password=$(openssl rand -hex 24)
qdrant_key=$(openssl rand -hex 24)
s3_password=$(openssl rand -hex 24)
session_secret=$(openssl rand -hex 32)
oidc_password=$(openssl rand -hex 20)
sed \
  -e "s/^ENABLE_DEMO_AUTH=.*/ENABLE_DEMO_AUTH=$demo/" \
  -e "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$postgres_password/" \
  -e "s/^QDRANT_API_KEY=.*/QDRANT_API_KEY=$qdrant_key/" \
  -e "s/^REDIS_PASSWORD=.*/REDIS_PASSWORD=$redis_password/" \
  -e "/^DATABASE_URL=/s/REPLACE_ME/$postgres_password/" \
  -e "/^REDIS_URL=/s/REPLACE_ME/$redis_password/" \
  -e "s/^S3_SECRET_KEY=.*/S3_SECRET_KEY=$s3_password/" \
  -e "s/^SESSION_SECRET=.*/SESSION_SECRET=$session_secret/" \
  -e "s/^OIDC_ADMIN_PASSWORD=.*/OIDC_ADMIN_PASSWORD=$oidc_password/" \
  .env.example > .env
printf '%s\n' 'Created .env with local credentials.'
