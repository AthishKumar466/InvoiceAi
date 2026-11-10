#!/usr/bin/env bash
# Runs the whole backend test suite against a real local PostgreSQL server.
# Needs the toolchain from scripts/bootstrap_toolchain.sh.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
BIN="$ROOT/.tools/conda/bin"
DATA="$ROOT/.tools/pgdata"
PORT=55432

[ -d "$DATA" ] || "$BIN/initdb" -D "$DATA" -U invoiceai --auth=trust -E UTF8 >/dev/null
"$BIN/pg_ctl" -D "$DATA" -o "-p $PORT -k $DATA" -l "$DATA/log" -w start >/dev/null
trap '"$BIN/pg_ctl" -D "$DATA" -m fast -w stop >/dev/null' EXIT
"$BIN/createdb" -h 127.0.0.1 -p "$PORT" -U invoiceai invoiceai_test 2>/dev/null || true

cd "$ROOT/backend"
TEST_DATABASE_URL="postgresql+psycopg://invoiceai@127.0.0.1:$PORT/invoiceai_test" \
  .venv/bin/python -W ignore -m pytest tests -q
