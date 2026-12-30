"""Clips in one SQLite file. Plain SQL only, so tables can be copied to D1."""

import hashlib
import sqlite3
from contextlib import closing
from pathlib import Path

import soundfile as sf

from mine.detect import Candidate

FILENAME = "mine.db"

# Clips are kept for good, so anything that points at one stays valid.
# Picks are the numbered list from the latest detect run of a session.
SCHEMA = """
CREATE TABLE IF NOT EXISTS clips (
    id TEXT PRIMARY KEY,
    session TEXT NOT NULL,
    take INTEGER NOT NULL,
    track TEXT NOT NULL,
    start_sample INTEGER NOT NULL,
    end_sample INTEGER NOT NULL,
    samplerate INTEGER NOT NULL,
    bpm REAL,
    bpm_source TEXT,
    files TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS picks (
    session TEXT NOT NULL,
    number INTEGER NOT NULL,
    clip_id TEXT NOT NULL REFERENCES clips(id),
    category TEXT NOT NULL,
    score REAL NOT NULL,
    PRIMARY KEY (session, number)
);
"""


def session_name(project: Path) -> str:
    return project.resolve().name


def clip_id(session: str, item: Candidate, start: int, end: int) -> str:
    """Same span of the same audio, same ID, whichever category picked it."""
    # Whole samples share a take and track, so their file tells them apart.
    source = item.files if item.category == "sample" else item.track
    key = "\n".join([session, str(item.take), source, str(start), str(end)])
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def save(path: Path, project: Path, candidates: list[Candidate]) -> None:
    session = session_name(project)
    rates: dict[str, int] = {}
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.executescript(SCHEMA)
        with db:
            db.execute("DELETE FROM picks WHERE session = ?", (session,))
            for number, item in enumerate(candidates, 1):
                first = item.files.split("|")[0]
                if first not in rates:
                    rates[first] = sf.info(project / first).samplerate
                rate = rates[first]
                start, end = round(item.start * rate), round(item.end * rate)
                key = clip_id(session, item, start, end)
                db.execute(
                    "INSERT INTO clips VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                    " ON CONFLICT (id) DO UPDATE SET bpm = excluded.bpm,"
                    " bpm_source = excluded.bpm_source, files = excluded.files",
                    (
                        key,
                        session,
                        item.take,
                        item.track,
                        start,
                        end,
                        rate,
                        item.bpm,
                        item.bpm_source,
                        item.files,
                    ),
                )
                db.execute(
                    "INSERT INTO picks VALUES (?, ?, ?, ?, ?)",
                    (session, number, key, item.category, item.score),
                )


def load(path: Path, project: Path) -> dict[int, Candidate]:
    """The latest picks for a session, by number."""
    rows = []
    if path.exists():
        with closing(sqlite3.connect(path)) as db:
            rows = db.execute(
                "SELECT number, category, take, track, start_sample * 1.0 / samplerate,"
                " end_sample * 1.0 / samplerate, score, bpm, bpm_source, files"
                " FROM picks JOIN clips ON clips.id = picks.clip_id"
                " WHERE picks.session = ? ORDER BY number",
                (session_name(project),),
            ).fetchall()
    if not rows:
        raise SystemExit(f"no candidates for {project} in {path}, run mine detect first")
    return {number: Candidate(*rest) for number, *rest in rows}
