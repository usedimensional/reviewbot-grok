#!/bin/sh
# Install dependencies and start Reviewbot on $PORT.
set -eu
cd "$(dirname "$0")"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is required to install Reviewbot." >&2
  exit 1
fi

if [ -z "${PORT:-}" ]; then
  echo "PORT environment variable is required." >&2
  exit 1
fi

uv sync
exec uv run uvicorn app:app --host 0.0.0.0 --port "$PORT"
