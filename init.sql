-- 처음 DB를 만들 때 한 번만 실행됨
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE chat_chunks (
  id          bigserial PRIMARY KEY,
  source      text NOT NULL,          -- 'claude' | 'codex' | 'agy'
  machine     text NOT NULL,          -- 'home' | 'mac' | 'laptop'
  session_id  text NOT NULL,
  project     text,                   -- 작업 폴더
  role        text NOT NULL,          -- 'user' | 'assistant'
  chunk_index int  NOT NULL,          -- 세션 안에서의 순서
  created_at  timestamptz,
  content     text NOT NULL,
  embedding   vector(768),            -- 임베딩은 나중에 채움
  UNIQUE (source, machine, session_id, chunk_index)   -- 같은 내용 두 번 안 들어가게
);

CREATE INDEX ON chat_chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ON chat_chunks (source, created_at);
