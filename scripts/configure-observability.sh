#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")/.."
umask 077
mkdir -p .local
config=.local/langfuse.env

if [[ -e "$config" || -L "$config" ]]; then
  printf '%s\n' 'Keeping the existing .local/langfuse.env file.'
  exit 0
fi

cat > "$config" <<CONFIG
LF_DATABASE_PASSWORD=$(openssl rand -hex 24)
LF_CLICKHOUSE_PASSWORD=$(openssl rand -hex 24)
LF_REDIS_PASSWORD=$(openssl rand -hex 24)
LF_STORAGE_PASSWORD=$(openssl rand -hex 24)
LF_SESSION_SECRET=$(openssl rand -hex 32)
LF_SALT=$(openssl rand -hex 32)
LF_ENCRYPTION_KEY=$(openssl rand -hex 32)
LF_OPERATOR_PASSWORD=$(openssl rand -hex 24)
LANGFUSE_PUBLIC_KEY=pk-lf-$(openssl rand -hex 18)
LANGFUSE_SECRET_KEY=sk-lf-$(openssl rand -hex 32)
LANGFUSE_CONTAINER_HOST=http://langfuse-web:3000
CONFIG
printf '%s\n' 'Created .local/langfuse.env with local observability credentials.'
