#!/usr/bin/env bash
# 대화 DB 갱신 (집 컴퓨터, 2026-11-15~)
#   집 컴퓨터 기록(machine=home) + 맥 기록(집 컴퓨터가 ssh mac으로 raw/mac에 가져옴, machine=mac)
#   + 수업자료 + 파이널프로젝트 자료 → 임베딩
# 매일 06:00 cron 실행 (로그: logs/update.log). 맥 기록도 이 스크립트가 직접 가져온다(2026-11-18~).
set -euo pipefail
cd "$(dirname "$0")"
[ -f "$HOME/.dev_paths" ] && . "$HOME/.dev_paths"
set -a; . ./.env; set +a
echo "== $(date '+%F %T') 시작"

if ! docker compose up -d --wait db >/dev/null 2>&1; then
  echo "DB를 켤 수 없음 — docker 상태 확인" >&2
  exit 1
fi

echo "== 집 컴퓨터 기록 수집"
uv run -q collect_claude.py --machine home
uv run -q collect_codex.py  --machine home
uv run -q collect_agy.py    --machine home

echo "== 맥 기록 가져오기 (맥은 읽기만, --delete 없음. 맥이 꺼져 있으면 건너뜀)"
if ssh -o BatchMode=yes -o ConnectTimeout=8 mac true 2>/dev/null; then
  mkdir -p raw/mac/claude raw/mac/codex raw/mac/agy
  rsync -a -e "ssh -o BatchMode=yes" mac:.claude/projects raw/mac/claude/ || echo "  (claude 가져오기 실패)"
  rsync -a -e "ssh -o BatchMode=yes" mac:.codex/sessions raw/mac/codex/ || echo "  (codex 가져오기 실패)"
  rsync -a -e "ssh -o BatchMode=yes" mac:.gemini/antigravity-cli/conversations mac:.gemini/antigravity-cli/history.jsonl raw/mac/agy/ || echo "  (agy 가져오기 실패)"
else
  echo "  (맥 연결 안 됨 — 지난번 가져온 기록으로 진행)"
fi

echo "== 맥 기록 수집"
if [ -d raw/mac ]; then
  if [ -d raw/mac/claude/projects ];  then uv run -q collect_claude.py --machine mac --root raw/mac/claude/projects; fi
  if [ -d raw/mac/codex ];            then uv run -q collect_codex.py  --machine mac --root raw/mac/codex; fi
  if [ -d raw/mac/agy/conversations ]; then uv run -q collect_agy.py   --machine mac --root raw/mac/agy; fi
else
  echo "  (맥 기록 없음 — 맥이 켜져 있고 ssh mac 이 되는지 확인)"
fi

echo "== 선생님 수업자료 (GitLab)"
uv run -q collect_course.py || echo "  (GitLab 연결 안 됨 — 건너뜀)"

# 파이널프로젝트 DB는 2026-11-16 삭제 — 자료는 ~/docs/LastPj/DB 파일을 직접 읽는다

echo "== 임베딩"
uv run -q embed.py | tail -1
echo "== $(date '+%F %T') 끝"
