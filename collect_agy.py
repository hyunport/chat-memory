# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""Antigravity CLI(agy) 대화 기록(~/.gemini/antigravity-cli/conversations/*.db)을
chat_chunks 테이블에 넣는다.

agy는 대화를 SQLite 안에 protobuf(구글 바이너리 형식)로 저장한다.
공식 구조 문서가 없어서, 직접 확인한 칸 번호로 글을 꺼낸다 (2026-10 기준).
- steps.step_type 14 → 내 질문:  payload 19 → 2
- steps.step_type 15 → AI 답변:  payload 20 → 1   (20 → 3 은 생각 과정이라 뺌)
- 시간:                            payload 5 → 1 → 1 (초)
agy가 업데이트되어 구조가 바뀌면 이 번호를 다시 확인해야 한다.

사용법: uv run collect_agy.py [--machine mac] [--root ~/.gemini/antigravity-cli]
"""
import argparse
import json
import shutil
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import psycopg

from collect_claude import redact, split_chunks
from embed import dsn


def varint(b: bytes, i: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        x = b[i]
        i += 1
        result |= (x & 0x7F) << shift
        shift += 7
        if x < 0x80:
            return result, i


def fields(b: bytes) -> dict[int, list]:
    """protobuf 한 단계를 {칸 번호: [값, ...]}로 푼다. (숫자는 int, 나머지는 bytes)"""
    out: dict[int, list] = {}
    i = 0
    while i < len(b):
        key, i = varint(b, i)
        num, wire = key >> 3, key & 7
        if wire == 0:
            val, i = varint(b, i)
        elif wire == 2:
            n, i = varint(b, i)
            val, i = b[i:i + n], i + n
        elif wire == 1:
            val, i = None, i + 8
        elif wire == 5:
            val, i = None, i + 4
        else:
            raise ValueError("protobuf 아님")
        out.setdefault(num, []).append(val)
    return out


def get(b: bytes, *path: int):
    """칸 번호를 따라 내려가 첫 번째 값을 꺼낸다. 없으면 None."""
    for num in path:
        try:
            vals = fields(b).get(num)
        except (ValueError, IndexError):
            return None
        if not vals:
            return None
        b = vals[0]
    return b


def workspaces(root: Path) -> dict[str, str]:
    """history.jsonl에서 대화 id → 작업 폴더를 찾는다."""
    out = {}
    hist = root / "history.jsonl"
    if hist.exists():
        for line in hist.open(encoding="utf-8", errors="ignore"):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("conversationId"):
                out[rec["conversationId"]] = rec.get("workspace")
    return out


def read_conversation(db_path: Path):
    """대화 DB 하나에서 (role, created_at, text)를 순서대로 꺼낸다.
    agy가 쓰는 중일 수 있으니 임시 폴더에 복사해서 읽는다."""
    with tempfile.TemporaryDirectory() as tmp:
        for f in db_path.parent.glob(db_path.name + "*"):     # .db, .db-wal, .db-shm
            shutil.copy(f, tmp)
        db = sqlite3.connect(Path(tmp) / db_path.name)
        rows = db.execute(
            "SELECT step_type, step_payload FROM steps WHERE step_type IN (14, 15) ORDER BY idx"
        ).fetchall()
        db.close()
    for step_type, payload in rows:
        if not payload:
            continue
        raw = get(payload, 19, 2) if step_type == 14 else get(payload, 20, 1)
        if not raw:
            continue
        secs = get(payload, 5, 1, 1)
        ts = datetime.fromtimestamp(secs, timezone.utc) if isinstance(secs, int) else None
        text = raw.decode("utf-8", errors="ignore").strip()
        if text:
            yield ("user" if step_type == 14 else "assistant"), ts, text


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--machine", default="mac")
    ap.add_argument("--root", default="~/.gemini/antigravity-cli")
    args = ap.parse_args()

    root = Path(args.root).expanduser()
    ws = workspaces(root)
    files = sorted((root / "conversations").glob("*.db"))
    total_new = empty = 0
    with psycopg.connect(dsn()) as conn:
        for f in files:
            session_id, idx, new = f.stem, 0, 0
            for role, ts, text in read_conversation(f):
                for chunk in split_chunks(redact(text)):
                    cur = conn.execute(
                        """INSERT INTO chat_chunks
                           (source, machine, session_id, project, role, chunk_index, created_at, content)
                           SELECT 'agy', %s, %s, %s, %s, %s, %s, %s
                           WHERE NOT EXISTS (   -- 다른 기기에서 이미 넣은 같은 대화면 건너뜀
                               SELECT 1 FROM chat_chunks
                               WHERE source = 'agy' AND session_id = %s AND machine <> %s)
                           ON CONFLICT DO NOTHING""",
                        (args.machine, session_id, ws.get(session_id), role, idx, ts, chunk, session_id, args.machine),
                    )
                    new += cur.rowcount
                    idx += 1
            empty += idx == 0
            total_new += new
    print(f"완료: 대화 {len(files)}개 (내용 없는 대화 {empty}개), 새로 넣은 청크 {total_new}개")


if __name__ == "__main__":
    main()
