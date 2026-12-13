# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["fastapi>=0.115", "uvicorn>=0.32", "sentence-transformers>=3.3", "torch>=2.5"]
# ///
"""리랭커 서버 (집 컴퓨터 전용, 127.0.0.1:8081). 2026-11-15
POST /rerank {"query": "...", "documents": ["...", ...], "top_n": 8}
 → {"results": [{"index": 3, "score": 0.91}, ...]}  (점수 높은 순)
모델: BAAI/bge-reranker-v2-m3 (GPU, fp16)
"""
import sys
MODEL = "BAAI/bge-reranker-v2-m3"
if "--download" in sys.argv:
    from huggingface_hub import snapshot_download
    print(snapshot_download(MODEL)); sys.exit(0)

import torch
from fastapi import FastAPI
from pydantic import BaseModel
from sentence_transformers import CrossEncoder

device = "cuda" if torch.cuda.is_available() else "cpu"
model = CrossEncoder(MODEL, max_length=1024, device=device,
                     model_kwargs={"torch_dtype": torch.float16} if device == "cuda" else {})
app = FastAPI()

class Req(BaseModel):
    query: str
    documents: list[str]
    top_n: int | None = None

@app.get("/health")
def health():
    return {"ok": True, "device": device, "model": MODEL}

@app.post("/rerank")
def rerank(r: Req):
    if not r.documents:
        return {"results": []}
    scores = model.predict([(r.query, d) for d in r.documents], batch_size=16,
                           activation_fn=torch.nn.Sigmoid(), convert_to_numpy=True)
    order = sorted(range(len(scores)), key=lambda i: -float(scores[i]))
    if r.top_n:
        order = order[: r.top_n]
    return {"results": [{"index": i, "score": round(float(scores[i]), 4)} for i in order]}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8081, log_level="warning")
