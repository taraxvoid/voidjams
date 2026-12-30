import sqlite3
from contextlib import closing
from dataclasses import replace

import numpy as np
import pytest
import soundfile as sf

from mine import store
from mine.detect import Candidate

RATE = 48000


@pytest.fixture
def project(tmp_path):
    folder = tmp_path / "Set Project"
    folder.mkdir()
    for name in ("a.wav", "b.wav"):
        sf.write(folder / name, np.zeros(RATE), RATE)
    return folder


def clip(**changes):
    base = Candidate("unique", 1, "Synth", 0.25, 0.75, 3.5, 120.0, "estimated", "a.wav")
    return replace(base, **changes)


def ids(path):
    with closing(sqlite3.connect(path)) as db:
        return [row[0] for row in db.execute("SELECT id FROM clips ORDER BY id")]


def test_round_trip(project, tmp_path):
    items = [
        clip(),
        clip(category="ensemble", track="", files="a.wav|b.wav", bpm=None, bpm_source=None),
    ]

    store.save(tmp_path / "mine.db", project, items)

    assert store.load(tmp_path / "mine.db", project) == {1: items[0], 2: items[1]}


def test_rerun_keeps_ids_and_old_clips(project, tmp_path):
    path = tmp_path / "mine.db"
    store.save(path, project, [clip(), clip(start=0.0)])
    before = ids(path)

    store.save(path, project, [clip(score=9.0)])

    assert ids(path) == before
    assert store.load(path, project) == {1: clip(score=9.0)}


def test_one_clip_can_be_a_detector_pick_and_a_random_pick(project, tmp_path):
    items = [clip(), clip(category="random", score=0.0)]

    store.save(tmp_path / "mine.db", project, items)

    assert len(ids(tmp_path / "mine.db")) == 1
    assert [c.category for c in store.load(tmp_path / "mine.db", project).values()] == [
        "unique",
        "random",
    ]


def test_takes_and_equal_length_samples_stay_distinct(project, tmp_path):
    whole = clip(category="sample", take=-1, track="Vocals", start=0.0, end=1.0)
    items = [clip(), clip(take=2), whole, replace(whole, files="b.wav")]

    store.save(tmp_path / "mine.db", project, items)

    assert len(ids(tmp_path / "mine.db")) == 4


def test_sessions_share_a_file_without_mixing(project, tmp_path):
    other = tmp_path / "Other Project"
    other.mkdir()
    sf.write(other / "a.wav", np.zeros(RATE), RATE)
    store.save(tmp_path / "mine.db", project, [clip()])
    store.save(tmp_path / "mine.db", other, [clip(score=1.0)])

    assert store.load(tmp_path / "mine.db", project)[1].score == 3.5
    assert len(ids(tmp_path / "mine.db")) == 2


def test_load_before_detect_says_so(project, tmp_path):
    with pytest.raises(SystemExit, match="run mine detect first"):
        store.load(tmp_path / "mine.db", project)
    assert not (tmp_path / "mine.db").exists()
