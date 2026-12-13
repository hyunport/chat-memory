# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""Claude Code 대화 기록(~/.claude/projects/*/*.jsonl)을 chat_chunks 테이블에 넣는다.

- 넣는 것: 내 질문(user 문자열), AI 답변(assistant text 블록)
- 빼는 것: 도구 실행/결과, thinking, 시스템 메시지, 슬래시 명령 출력
- 비밀 정보 패턴은 [가림]으로 바꾼다
- 같은 내용은 다시 실행해도 중복으로 들어가지 않는다

사용법: uv run collect_claude.py [--machine mac] [--root ~/.claude/projects]
"""
import argparse
import json
import os
import re
from pathlib import Path

import psycopg

CHUNK_SIZE = 1000

SECRET_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{20,}"),                          # OpenAI 등 API 키
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),                          # Google API 키
    re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"),                       # GitHub 토큰
    re.compile(r"(?i)([A-Z0-9_]*(?:KEY|TOKEN|SECRET|PASSWORD)[A-Z0-9_]*\s*[=:]\s*)\S+"),
]
SYSTEM_TAG = re.compile(r"<(system-reminder|local-command-[a-z]+|command-[a-z]+)>.*?</\1>", re.S)


def redact(text: str) -> str:
    for p in SECRET_PATTERNS:
        text = p.sub(lambda m: (m.group(1) if m.groups() else "") + "[가림]", text)
    return text


def clean(text: str) -> str:
    return SYSTEM_TAG.sub("", text).strip()


def split_chunks(text: str) -> list[str]:
    """빈 줄 기준으로 문단을 모아 CHUNK_SIZE 안팎으로 자른다."""
    chunks, cur = [], ""
    for para in text.split("\n\n"):
        while len(para) > CHUNK_SIZE:            # 한 문단이 너무 길면 강제로 자름
            if cur:
                chunks.append(cur)
                cur = ""
            chunks.append(para[:CHUNK_SIZE])
            para = para[CHUNK_SIZE:]
        if cur and len(cur) + len(para) + 2 > CHUNK_SIZE:
            chunks.append(cur)
            cur = para
        else:
            cur = f"{cur}\n\n{para}" if cur else para
    if cur.strip():
        chunks.append(cur)
    return chunks


def read_session(path: Path):
    """세션 파일 하나에서 (role, created_at, project, text)를 순서대로 꺼낸다."""
    for line in path.open(encoding="utf-8", errors="ignore"):
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("isMeta") or rec.get("isSidechain"):
            continue
        msg = rec.get("message") or {}
        content = msg.get("content")
        if rec.get("type") == "user" and isinstance(content, str):
            text = clean(content)
        elif rec.get("type") == "assistant" and isinstance(content, list):
            text = "\n\n".join(b["text"] for b in content if b.get("type") == "text").strip()
        else:
            continue
        if text:
            yield msg.get("role", rec["type"]), rec.get("timestamp"), rec.get("cwd"), text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--machine", default="mac")
    ap.add_argument("--root", default="~/.claude/projects")
    args = ap.parse_args()

    dsn = (f"host=127.0.0.1 port=5432 dbname={os.environ['POSTGRES_DB']} "
           f"user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']}")
    files = sorted(Path(args.root).expanduser().glob("*/*.jsonl"))
    total_new = 0
    with psycopg.connect(dsn) as conn:
        for f in files:
            session_id, idx, new = f.stem, 0, 0
            for role, ts, cwd, text in read_session(f):
                for chunk in split_chunks(redact(text)):
                    cur = conn.execute(
                        """INSERT INTO chat_chunks
                           (source, machine, session_id, project, role, chunk_index, created_at, content)
                           SELECT 'claude', %s, %s, %s, %s, %s, %s, %s
                           WHERE NOT EXISTS (   -- 다른 기기에서 이미 넣은 같은 대화면 건너뜀
                               SELECT 1 FROM chat_chunks
                               WHERE source = 'claude' AND session_id = %s AND machine <> %s)
                           ON CONFLICT DO NOTHING""",
                        (args.machine, session_id, cwd, role, idx, ts, chunk, session_id, args.machine),
                    )
                    new += cur.rowcount
                    idx += 1
            total_new += new
    print(f"완료: 파일 {len(files)}개, 새로 넣은 청크 {total_new}개")


if __name__ == "__main__":
    main()
