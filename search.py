# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""지난 대화를 뜻으로 검색한다.

사용법: uv run search.py "SSH 키 암호가 틀렸을 때" [-n 5] [--source claude|codex|agy|course|chat]
        --source chat 은 수업자료를 뺀 대화 기록 전체
"""
import argparse

import psycopg

from embed import dsn, embed, rerank


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("-n", type=int, default=5)
    ap.add_argument("--source", choices=["claude", "codex", "agy", "course", "project_doc", "chat"])
    ap.add_argument("--no-rerank", action="store_true", help="리랭커 없이 BGE-M3 순서만 (비교용)")
    args = ap.parse_args()
    n_candidates = args.n if args.no_rerank else min(max(args.n * 4, 30), 60)

    [qvec] = embed([args.query])
    where, params = "embedding IS NOT NULL", [str(qvec)]
    if args.source == "chat":
        where += " AND source IN ('claude', 'codex', 'agy')"
    elif args.source:
        where += " AND source = %s"
        params.append(args.source)
    params += [str(qvec), n_candidates]
    with psycopg.connect(dsn()) as conn:
        conn.execute("SET hnsw.ef_search = 100")
        rows = conn.execute(
            """SELECT 1 - (embedding <=> %s::vector) AS score,
                      source, machine, role,
                      to_char(created_at AT TIME ZONE 'Asia/Seoul', 'YYYY-MM-DD HH24:MI') AS t,
                      content
               FROM chat_chunks
               WHERE """ + where + """
               ORDER BY embedding <=> %s::vector
               LIMIT %s""",
            params,
        ).fetchall()
    order = None if args.no_rerank else rerank(args.query, [r[5] for r in rows], args.n)
    picked = [(r, None) for r in rows[: args.n]] if order is None else [(rows[i], s) for i, s in order]
    for (score, source, machine, role, t, content), rs in picked:
        preview = " ".join(content.split())[:150]
        head = f"[관련도 {rs:.2f} · 유사도 {score:.2f}]" if rs is not None else f"[유사도 {score:.2f}]"
        print(f"{head} {t}  {source}/{machine}  {role}\n    {preview}\n")


if __name__ == "__main__":
    main()
