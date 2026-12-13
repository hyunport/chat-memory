# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2"]
# ///
"""기존 청크를 BGE-M3(Ollama, 1024차원)로 다시 임베딩해 embedding_bge 컬럼을 채운다. (2026-11-15 이전용 1회성)
중간에 멈춰도 다시 실행하면 비어 있는 것부터 이어서 한다."""
import json, os, sys, time, urllib.request
from pathlib import Path
HERE = Path(__file__).resolve().parent
for line in (HERE / ".env").read_text().splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip())
import psycopg
URL = os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434") + "/api/embed"
BATCH = 32
def embed(texts):
    body = json.dumps({"model": "bge-m3", "input": texts, "keep_alive": "30m"}).encode()
    req = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=600))["embeddings"]
dsn = (f"host={os.environ.get('POSTGRES_HOST','127.0.0.1')} port={os.environ.get('POSTGRES_PORT','5432')} "
       f"dbname={os.environ['POSTGRES_DB']} user={os.environ['POSTGRES_USER']} password={os.environ['POSTGRES_PASSWORD']}")
with psycopg.connect(dsn) as conn:
    total = conn.execute("SELECT count(*) FROM chat_chunks WHERE embedding_bge IS NULL").fetchone()[0]
    print(f"시작: 남은 청크 {total}개", flush=True)
    done, t0, last = 0, time.time(), 0
    while True:
        rows = conn.execute("SELECT id, content FROM chat_chunks WHERE embedding_bge IS NULL ORDER BY id LIMIT %s", (BATCH,)).fetchall()
        if not rows: break
        vecs = embed([r[1] for r in rows])
        assert len(vecs) == len(rows) and len(vecs[0]) == 1024
        with conn.cursor() as cur:
            cur.executemany("UPDATE chat_chunks SET embedding_bge = %s::vector WHERE id = %s", [(str(v), r[0]) for v, r in zip(vecs, rows)])
        conn.commit(); done += len(rows)
        if done - last >= 2000 or done == total:
            last = done; el = time.time() - t0; rate = done / el
            print(f"{done}/{total} ({done*100//max(total,1)}%) {rate:.1f}개/초, 남은 시간 약 {(total-done)/rate/60:.0f}분", flush=True)
    print(f"완료: {done}개, {(time.time()-t0)/60:.1f}분", flush=True)
