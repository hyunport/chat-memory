# /// script
# requires-python = ">=3.12"
# dependencies = ["psycopg[binary]>=3.2", "pypdf>=5", "python-pptx>=1"]
# ///
"""선생님 수업자료(GitLab 저장소)를 chat_chunks 테이블에 넣는다.

- raw/course/<저장소>를 git pull 해서 최신으로 맞춘 뒤, git에 올라간 모든 파일을 넣는다
  (pdf·pptx는 글자만 뽑아서)
- 파일 내용이 바뀌면 옛 내용을 지우고 새로 넣는다 (session_id = 내용 지문:경로)
- 저장소에서 사라진 파일은 DB에서도 지운다

사용법: uv run collect_course.py
"""
import subprocess
from pathlib import Path

import psycopg

from collect_claude import redact, split_chunks
from embed import dsn

ROOT = Path(__file__).resolve().parent / "raw" / "course"
REPOS = {
    "aio-01d4-stu": "<수업 자료 저장소 주소>",
    "install-sh": "<수업 자료 저장소 주소>",
}


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout


def tracked_files(repo: Path):
    """git에 올라간 파일의 (내용 지문, 경로)를 꺼낸다."""
    for line in git(repo, "ls-files", "-s", "-z").split("\0"):
        if not line:
            continue
        meta, path = line.split("\t", 1)
        yield meta.split()[1], path


def read_text(f: Path) -> str:
    """파일에서 글자를 꺼낸다. pdf·pptx는 글자만 뽑고, 그 밖의 바이너리는 빈 글자."""
    if f.suffix == ".pdf":
        from pypdf import PdfReader
        return "\n\n".join(p.extract_text() or "" for p in PdfReader(f).pages)
    if f.suffix == ".pptx":
        from pptx import Presentation
        return "\n\n".join(sh.text_frame.text for slide in Presentation(f).slides
                             for sh in slide.shapes if sh.has_text_frame)
    data = f.read_bytes()
    return "" if b"\0" in data[:8000] else data.decode("utf-8", errors="ignore")


def main():
    ROOT.mkdir(parents=True, exist_ok=True)
    total_new = total_files = removed = 0
    with psycopg.connect(dsn()) as conn:
        for name, url in REPOS.items():
            repo = ROOT / name
            if repo.exists():
                git(repo, "pull", "-q", "--ff-only")
            else:
                subprocess.run(["git", "clone", "-q", url, str(repo)], check=True)

            current = {f"{blob[:12]}:{path}": path for blob, path in tracked_files(repo)}
            total_files += len(current)

            # 바뀌었거나 사라진 파일의 옛 내용 지우기
            cur = conn.execute(
                "DELETE FROM chat_chunks WHERE source = 'course' AND project = %s "
                "AND NOT (session_id = ANY(%s))", (name, list(current)))
            removed += cur.rowcount

            have = {r[0] for r in conn.execute(
                "SELECT DISTINCT session_id FROM chat_chunks WHERE source = 'course' AND project = %s",
                (name,))}
            for sid, path in current.items():
                if sid in have:                       # 이미 넣은 같은 내용이면 건너뜀
                    continue
                text = read_text(repo / path)
                if not text.strip():
                    continue
                when = git(repo, "log", "-1", "--format=%cI", "--", path).strip() or None
                for idx, chunk in enumerate(split_chunks(redact(f"[{path}]\n\n{text}"))):
                    cur = conn.execute(
                        """INSERT INTO chat_chunks
                           (source, machine, session_id, project, role, chunk_index, created_at, content)
                           VALUES ('course', 'gitlab', %s, %s, 'doc', %s, %s, %s)
                           ON CONFLICT DO NOTHING""",
                        (sid, name, idx, when, chunk),
                    )
                    total_new += cur.rowcount
    print(f"완료: 파일 {total_files}개, 새로 넣은 청크 {total_new}개, 지운 옛 청크 {removed}개")


if __name__ == "__main__":
    main()
