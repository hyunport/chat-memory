#!/usr/bin/env bash
# 사용법: ./search.sh "찾을 내용" [-n 개수]
set -euo pipefail
cd "$(dirname "$0")"
set -a; . ./.env; set +a
uv run -q search.py "$@"
