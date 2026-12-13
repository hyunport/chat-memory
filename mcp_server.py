# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2", "mcp>=2"]
# ///
"""대화 DB 검색 도구(MCP 서버). Claude Code, Codex, agy에 연결해서 쓴다.

등록 예: claude mcp add -s user chat-memory -- uv run --script <이 파일 경로>
"""
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

# .env를 직접 읽어 환경변수로 넣는다 (CLI가 실행할 때는 .env를 불러 주지 않으므로)
for line in (HERE / ".env").read_text().splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())

import psycopg  # noqa: E402
from mcp.server.mcpserver import MCPServer  # noqa: E402

from embed import dsn, embed, rerank  # noqa: E402

mcp = MCPServer("chat-memory")


@mcp.tool()
def search_chats(query: str, limit: int = 8, source: str | None = None,
                 machine: str | None = None, use_rerank: bool = True) -> str:
    """사용자가 예전에 Claude Code / Codex / Antigravity(agy) CLI와 나눈 대화와
    선생님 수업자료(GitLab aio-01d4-stu, install-sh)를 뜻으로 검색한다.
    "예전에", "지난번에", "그때 어떻게 했지" 같은 질문이나, 과거 작업·수업 내용·Lab 자료를 찾을 때 쓴다.

    Args:
        query: 찾을 내용 (자연어, 한국어 가능)
        limit: 결과 개수 (기본 8, 최대 30)
        source: 'claude' | 'codex' | 'agy' | 'course'(수업자료) | 'project_doc'(프로젝트 지정 문서)
        machine: 'home'(집 컴퓨터, 2026-11-15부터 주 작업) | 'mac' | 'laptop' 중 하나로 좁힐 때
        use_rerank: True(기본)면 BGE-M3로 후보를 넉넉히 뽑은 뒤 리랭커로 다시 골라 정확도를 높인다
    """
    limit = min(max(limit, 1), 30)
    n_candidates = min(max(limit * 4, 30), 60) if use_rerank else limit
    [qvec] = embed([query])
    where, params = ["embedding IS NOT NULL"], [str(qvec)]
    if source:
        where.append("source = %s")
        params.append(source)
    if machine:
        where.append("machine = %s")
        params.append(machine)
    params += [str(qvec), n_candidates]
    with psycopg.connect(dsn()) as conn:
        conn.execute("SET hnsw.ef_search = 100")
        rows = conn.execute(
            f"""SELECT 1 - (embedding <=> %s::vector), source, machine, role, project,
                       to_char(created_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI'),
                       session_id, content
                FROM chat_chunks WHERE {' AND '.join(where)}
                ORDER BY embedding <=> %s::vector LIMIT %s""",
            params,
        ).fetchall()
    if not rows:
        return "검색 결과 없음"
    order = rerank(query, [r[7] for r in rows], limit) if use_rerank else None
    if order is None:   # 리랭커 미사용/꺼짐 → 임베딩 순서
        picked = [(r, None) for r in rows[:limit]]
    else:
        picked = [(rows[i], s) for i, s in order]
    return "\n\n---\n\n".join(
        (f"[관련도 {rs:.2f} · 유사도 {score:.2f}]" if rs is not None else f"[유사도 {score:.2f}]")
        + f" {t} · {src}/{mach} · {role} · 폴더 {proj or '-'} · 세션 {sid[:8]}\n{content}"
        for (score, src, mach, role, proj, t, sid, content), rs in picked
    )


if __name__ == "__main__":
    mcp.run()
