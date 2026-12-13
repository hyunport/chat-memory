# chat-memory

AI와 나눈 대화를 모아 두고, 다시 찾아 쓰는 검색 시스템입니다.

## 왜 만들었나

수업과 프로젝트를 Claude Code, Codex, Antigravity 세 가지 AI 코딩 도구로 나눠 하다 보니, "그때 그 결정을 어디서 했더라"를 찾기가 어려웠습니다.

- 대화가 맥, 학원 노트북, 집 PC에 흩어져 있었습니다.
- 도구마다 기록 형식이 달랐습니다.
- 단어 검색으로는 "뜻이 비슷한 대화"를 못 찾았습니다.

그래서 기록을 한곳에 모으고, 뜻으로 찾는 검색을 만들었습니다.

## 무엇을 하나

- **모으기**: 매일 06:00에 세 도구의 대화 기록(집 PC + 맥)과 수업 자료를 가져와 DB에 넣습니다. API 키·토큰처럼 보이는 값은 넣기 전에 가립니다.
- **뜻으로 찾기**: 문장을 숫자 벡터로 바꿔(임베딩) 비슷한 대화를 찾고, 리랭커로 다시 순서를 매깁니다.
- **AI가 직접 찾기**: MCP 서버로 연결해, AI 코딩 도구가 대화 중에 "예전에 어떻게 했지"를 스스로 검색합니다.

## 어떻게 돌아가나

```mermaid
flowchart LR
  H[집 PC 대화<br>Claude Code·Codex·agy] --> C[쪼개서 DB에 넣기<br>비밀값 가림]
  M[맥 대화<br>ssh로 가져옴] --> C
  G[수업 자료] --> C
  C --> E[BGE-M3 임베딩<br>Ollama · GPU · 1024차원]
  E --> D[(PostgreSQL + pgvector)]
  D --> R[리랭커<br>bge-reranker-v2-m3]
  R --> Q[검색 결과<br>CLI · MCP]
```

| 부분 | 쓴 것 |
| --- | --- |
| DB | PostgreSQL 17 + pgvector (Docker Compose) |
| 임베딩 | Ollama `bge-m3` (로컬 GPU, 외부 API 없음) |
| 리랭커 | `bge-reranker-v2-m3` (`reranker/server.py`, systemd 서비스) |
| 수집 | `collect_claude.py`, `collect_codex.py`, `collect_agy.py`, `collect_course.py` + `update.sh`(cron) |
| 검색 | `search.py`, `search.sh`, `mcp_server.py` |

## 결과

- 2026-09-27 이후 AI 코딩 세션 571개, 대화 조각 25,575개와 수업 자료를 합쳐 88,280개 조각이 쌓였습니다 (2026-12-13 기준).
- 집 PC 한 대에서 매일 자동으로 돌아갑니다. 임베딩과 리랭킹 모두 로컬 GPU를 써서, 대화 내용이 외부 API로 나가지 않습니다.
- 지난 결정이나 작업 방법을 찾을 때, 기억에 기대지 않고 기록에서 근거를 찾습니다.

## 실행 방법

```bash
cp .env.example .env          # DB 접속값 채우기
docker compose up -d          # PostgreSQL + pgvector
ollama pull bge-m3            # 임베딩 모델
uv run --script reranker/server.py   # 리랭커 (127.0.0.1:8081)

./update.sh                   # 모으기 → 임베딩
./search.sh "지난번 배포 스크립트 어떻게 만들었지"
```

## 참고

- 공개용 사본입니다. 대화 원문(`raw/`), DB 백업, `.env`는 들어 있지 않습니다.
- 수업 자료 주소는 `<수업 자료 저장소 주소>`로 가려 두었습니다.
- 자세한 사용법은 [docs/사용법.md](docs/사용법.md)에 있습니다.
