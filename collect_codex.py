# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""Codex 대화 기록(~/.codex/sessions/**/*.jsonl)을 chat_chunks 테이블에 넣는다.

- 넣는 것: 내 질문(user message), AI 답변(assistant message)
- 빼는 것: 개발자 지시문, 환경 정보, 도구 실행/결과, reasoning
- 자동 승인 검토용 세션(사람이 대화하지 않은 세션)은 통째로 뺀다

사용법: uv run collect_codex.py [--machine mac] [--root ~/.codex/sessions]
"""
import argparse
import json
from pathlib import Path

import psycopg

from collect_claude import redact, split_chunks
from embed import dsn

# 이 글로 시작하는 user 메시지는 사람이 쓴 것이 아니라 Codex가 붙인 정보
SKIP_PREFIXES = ("<environment_context", "<in-app-browser-context", "<external_codex_apps",
                 "<turn_aborted", "<user_instructions", "<permissions")
REVIEWER_PREFIX = "The following is the Codex agent history"


def read_session(path: Path):
    """세션 파일에서 (session_id, cwd, [(role, created_at, text), ...])를 꺼낸다."""
    session_id, cwd, items = path.stem, None, []
    for line in path.open(encoding="utf-8", errors="ignore"):
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        p = rec.get("payload") or {}
        if rec.get("type") == "session_meta":
            session_id, cwd = p.get("id", session_id), p.get("cwd")
            continue
        if rec.get("type") != "response_item" or p.get("type") != "message":
            continue
        role = p.get("role")
        if role not in ("user", "assistant"):
            continue
        text = "".join(b.get("text", "") for b in p.get("content", [])).strip()
        if role == "user":
            if text.startswith(REVIEWER_PREFIX):
                return session_id, cwd, []          # 자동 승인 검토 세션
            if text.startswith(SKIP_PREFIXES):
                continue
        if text:
            items.append((role, rec.get("timestamp"), text))
    return session_id, cwd, items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--machine", default="mac")
    ap.add_argument("--root", default="~/.codex/sessions")
    args = ap.parse_args()

    files = sorted(Path(args.root).expanduser().rglob("*.jsonl"))
    total_new = skipped = 0
    with psycopg.connect(dsn()) as conn:
        for f in files:
            session_id, cwd, items = read_session(f)
            if not items:
                skipped += 1
                continue
            idx = new = 0
            for role, ts, text in items:
                for chunk in split_chunks(redact(text)):
                    cur = conn.execute(
                        """INSERT INTO chat_chunks
                           (source, machine, session_id, project, role, chunk_index, created_at, content)
                           SELECT 'codex', %s, %s, %s, %s, %s, %s, %s
                           WHERE NOT EXISTS (   -- 다른 기기에서 이미 넣은 같은 대화면 건너뜀
                               SELECT 1 FROM chat_chunks
                               WHERE source = 'codex' AND session_id = %s AND machine <> %s)
                           ON CONFLICT DO NOTHING""",
                        (args.machine, session_id, cwd, role, idx, ts, chunk, session_id, args.machine),
                    )
                    new += cur.rowcount
                    idx += 1
            total_new += new
    print(f"완료: 파일 {len(files)}개 (대화 없는 세션 {skipped}개 제외), 새로 넣은 청크 {total_new}개")


if __name__ == "__main__":
    main()
