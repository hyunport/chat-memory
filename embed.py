# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""embedding이 비어 있는 청크를 BGE-M3(집 컴퓨터 Ollama, 1024차원)로 채운다.

2026-11-15: OpenAI text-embedding-3-small(768) → BGE-M3(1024)로 교체. API 키 불필요.
옛 OpenAI 벡터는 embedding_openai768 컬럼에 백업으로 남아 있다.

사용법: uv run embed.py
설정(.env): OLLAMA_URL (집 컴퓨터 http://127.0.0.1:11434, 맥 http://100.x.x.x:11434), EMBED_MODEL=bge-m3
"""
import json
import os
import urllib.request

import psycopg

BATCH = 32


def dsn() -> str:
    return (f"host={os.environ.get('POSTGRES_HOST', '127.0.0.1')} port={os.environ.get('POSTGRES_PORT', '5432')} dbname={os.environ['POSTGRES_DB']} "
            f"user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']}")


def embed(texts: list[str]) -> list[list[float]]:
    url = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/") + "/api/embed"
    body = json.dumps({"model": os.environ.get("EMBED_MODEL", "bge-m3"), "input": texts,
                       "keep_alive": "30m"}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as res:
        return json.load(res)["embeddings"]


def rerank(query: str, documents: list[str], top_n: int) -> list[tuple[int, float]] | None:
    """리랭커(집 컴퓨터 127.0.0.1:8081, bge-reranker-v2-m3)로 다시 정렬한다.
    [(원래 인덱스, 관련도 0~1), ...] 점수 높은 순. 리랭커가 꺼져 있으면 None."""
    url = os.environ.get("RERANK_URL", "http://127.0.0.1:8081").rstrip("/") + "/rerank"
    body = json.dumps({"query": query, "documents": documents, "top_n": top_n}).encode()
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return [(r["index"], r["score"]) for r in json.load(res)["results"]]
    except Exception:
        return None


def main():
    done = 0
    with psycopg.connect(dsn()) as conn:
        while True:
            rows = conn.execute(
                "SELECT id, content FROM chat_chunks WHERE embedding IS NULL ORDER BY id LIMIT %s",
                (BATCH,),
            ).fetchall()
            if not rows:
                break
            vectors = embed([r[1] for r in rows])
            with conn.cursor() as cur:
                cur.executemany(
                    "UPDATE chat_chunks SET embedding = %s::vector WHERE id = %s",
                    [(str(v), r[0]) for v, r in zip(vectors, rows)],
                )
            conn.commit()
            done += len(rows)
            if done % 1000 < BATCH:
                print(f"{done}개 완료")
    print(f"완료: 청크 {done}개 (BGE-M3, 비용 없음)")


if __name__ == "__main__":
    main()
