"""CLI test: `llmwiki reindex` rebuilds the index without losing wiki pages.

Reproduces a full workspace lifecycle in a temp dir — init, hand-edit the
scaffolded structure pages and add a user-authored wiki page, then reindex —
and asserts the rebuilt SQLite index still carries every wiki page as a wiki
document with its content and frontmatter intact.
"""

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
LLMWIKI = REPO_ROOT / "llmwiki"


def _run(*args: str) -> None:
    """Invoke the real CLI entry point with the current interpreter."""
    subprocess.run(
        [sys.executable, str(LLMWIKI), *args],
        capture_output=True,
        text=True,
        check=True,
    )


def _read_documents(db_path: Path) -> list[sqlite3.Row]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        return conn.execute(
            "SELECT relative_path, source_kind, title, content, tags, date, metadata "
            "FROM documents"
        ).fetchall()
    finally:
        conn.close()


def test_reindex_preserves_wiki_pages_and_frontmatter(tmp_path):
    ws = tmp_path / "kb"

    # init: scaffolds wiki/overview.md, wiki/log.md, and .llmwiki/index.db.
    _run("init", str(ws))
    db = ws / ".llmwiki" / "index.db"
    assert db.exists()

    # Hand-edit the structure pages: give them real frontmatter + new bodies.
    overview_content = (
        "---\n"
        "title: Project Atlas Overview\n"
        "tags:\n"
        "  - overview\n"
        "  - curated\n"
        "date: 2024-05-01\n"
        "description: Hand-written summary of the Atlas research.\n"
        "---\n"
        "Hand-edited overview body.\n\n"
        "## Key Findings\n\nThe edited findings live here.\n"
    )
    (ws / "wiki" / "overview.md").write_text(overview_content, encoding="utf-8")

    log_content = (
        "---\n"
        "title: Research Log\n"
        "tags: [log]\n"
        "---\n"
        "2024-05-01 - kicked off the Atlas review.\n"
    )
    (ws / "wiki" / "log.md").write_text(log_content, encoding="utf-8")

    # A wiki page the user authored by hand (new file, not part of the scaffold).
    deep_dive_content = (
        "---\n"
        "title: Deep Dive\n"
        "tags:\n"
        "  - analysis\n"
        "---\n"
        "Detailed analysis written by the user.\n"
    )
    (ws / "wiki" / "deep-dive.md").write_text(deep_dive_content, encoding="utf-8")

    # Force a full rebuild of the index from the files on disk.
    _run("reindex", str(ws))

    rows = _read_documents(db)
    by_path = {r["relative_path"]: r for r in rows}

    # No duplicate rows survived the delete-and-rebuild.
    paths = [r["relative_path"] for r in rows]
    assert len(paths) == len(set(paths)), f"duplicate documents: {paths}"

    # Every wiki page is still indexed as a wiki document.
    for rel in ("wiki/overview.md", "wiki/log.md", "wiki/deep-dive.md"):
        assert rel in by_path, f"{rel} missing from rebuilt index"
        assert by_path[rel]["source_kind"] == "wiki"

    # Content is taken verbatim from disk, not overwritten.
    assert by_path["wiki/overview.md"]["content"] == overview_content
    assert by_path["wiki/log.md"]["content"] == log_content
    assert by_path["wiki/deep-dive.md"]["content"] == deep_dive_content

    # Frontmatter is parsed back out, not clobbered with filename-derived defaults.
    overview = by_path["wiki/overview.md"]
    assert overview["title"] == "Project Atlas Overview"
    assert json.loads(overview["tags"]) == ["overview", "curated"]
    assert overview["date"] == "2024-05-01"
    assert json.loads(overview["metadata"]) == {
        "description": "Hand-written summary of the Atlas research."
    }

    log = by_path["wiki/log.md"]
    assert log["title"] == "Research Log"
    assert json.loads(log["tags"]) == ["log"]

    deep_dive = by_path["wiki/deep-dive.md"]
    assert deep_dive["title"] == "Deep Dive"
    assert json.loads(deep_dive["tags"]) == ["analysis"]
