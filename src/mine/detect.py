"""Score candidate spans: ensemble, unique per track, random, and whole samples."""

import csv
import math
import random
from collections import defaultdict
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import numpy as np
import soundfile as sf

from mine import features, grid, inventory
from mine.config import Config

MIN_TAKE_SECONDS = 30
NEIGHBOURS = 5
SOLO_ACTIVE = 0.75


@dataclass
class Window:
    take: int
    start: float
    end: float
    bpm: float | None
    bpm_source: str | None


@dataclass
class Candidate:
    category: str
    take: int
    track: str  # empty for ensemble
    start: float
    end: float
    score: float
    bpm: float | None
    bpm_source: str | None
    files: str  # "|" separated, one per track in the span


def thresholds(by_track: dict[str, list[np.ndarray]], config: Config) -> dict[str, float]:
    """Active level per track: 12 dB over its quiet floor, kept within -60 to -45."""
    result = {}
    for track, levels in by_track.items():
        floor = float(np.percentile(np.concatenate(levels), 5))
        result[track] = config.thresholds.get(track, min(max(floor + 12, -60.0), -45.0))
    return result


def _rows(window: Window) -> slice:
    return slice(int(window.start), max(int(window.start) + 1, math.ceil(window.end)))


def overlap(a, b) -> float:
    """Shared time as a share of the shorter item. Different takes never overlap."""
    if a.take != b.take:
        return 0.0
    shared = min(a.end, b.end) - max(a.start, b.start)
    return max(0.0, shared) / min(a.end - a.start, b.end - b.start)


def pick(ranked: list[Candidate], quota: int) -> list[Candidate]:
    """Take the best, skipping any that mostly overlaps one already taken."""
    chosen: list[Candidate] = []
    for item in ranked:
        if len(chosen) >= quota:
            break
        if all(overlap(item, other) <= 0.5 for other in chosen):
            chosen.append(item)
    return chosen


def uniqueness(vectors: np.ndarray, windows: list[Window]) -> np.ndarray:
    """Mean distance to the nearest windows that are not adjacent in time."""
    spread = vectors.std(axis=0)
    scaled = (vectors - vectors.mean(axis=0)) / np.where(spread > 1e-9, spread, 1)
    take = np.array([w.take for w in windows])
    start = np.array([w.start for w in windows])
    length = np.array([w.end - w.start for w in windows])
    scores = np.zeros(len(windows))
    for i in range(len(windows)):
        distance = np.linalg.norm(scaled - scaled[i], axis=1)
        distance[(take == take[i]) & (np.abs(start - start[i]) < 2 * length[i])] = np.inf
        near = np.sort(distance)[:NEIGHBOURS]
        near = near[np.isfinite(near)]
        scores[i] = near.mean() if len(near) else 0.0
    return scores


def summarise(vectors: np.ndarray) -> np.ndarray:
    return np.concatenate([vectors.mean(axis=0), vectors.std(axis=0)])


def analyse(
    windows: list[Window],
    data: dict[int, dict[str, features.Features]],
    files: dict[int, dict[str, str]],
    config: Config,
) -> list[Candidate]:
    levels = defaultdict(list)
    for tracks in data.values():
        for track, found in tracks.items():
            levels[track].append(found.db)
    limit = thresholds(levels, config)
    # One column layout for every take, so ensemble vectors can be compared.
    names_in_any_take = sorted(levels)

    width = next(f.vectors.shape[1] for t in data.values() for f in t.values())
    solo: dict[str, list[tuple[Window, np.ndarray]]] = defaultdict(list)
    ensemble: list[tuple[Window, list[str], np.ndarray]] = []
    for window in windows:
        playing = []
        parts = []
        for track in names_in_any_take:
            found = data[window.take].get(track)
            # A file that stops inside the window cannot take part in it.
            if found is None or len(found.db) < int(window.end):
                parts.append(np.zeros(width))
                continue
            rows = _rows(window)
            db = found.db[rows]
            vectors = found.vectors[rows]
            active = np.mean(db > limit[track]) if len(db) else 0.0
            on = active >= 0.5
            parts.append(vectors.mean(axis=0) if on else np.zeros(width))
            if on:
                playing.append(track)
            # A clip on its own needs more sound in it than a part of a mix does.
            if active >= SOLO_ACTIVE:
                solo[track].append((window, summarise(vectors)))
        if len(playing) >= config.min_ensemble_tracks:
            ensemble.append((window, playing, np.concatenate(parts)))

    total = config.candidates
    random_count = round(total * config.random_share)
    ensemble_count = round(total * config.ensemble_share)
    unique_count = total - random_count - ensemble_count

    def candidate(category, window, track, score, names):
        return Candidate(
            category, window.take, track, window.start, window.end, round(float(score), 3),
            window.bpm, window.bpm_source, "|".join(files[window.take][n] for n in names),
        )

    result: list[Candidate] = []

    ranked_unique = {}
    for track, items in solo.items():
        scores = uniqueness(np.array([v for _, v in items]), [w for w, _ in items])
        order = np.argsort(-scores)
        ranked_unique[track] = [
            candidate("unique", items[i][0], track, scores[i], [track]) for i in order
        ]
    weight = {
        t: config.percussion_weight if t in config.percussion else 1.0 for t in ranked_unique
    }
    for track, ranked in sorted(ranked_unique.items()):
        quota = round(unique_count * weight[track] / sum(weight.values()))
        result += pick(ranked, quota)

    # Widest spans first, then the ones least like the other ensemble spans.
    if ensemble:
        windows_only = [w for w, _, _ in ensemble]
        rarity = uniqueness(np.array([v for _, _, v in ensemble]), windows_only)
        top = rarity.max() or 1.0
        count = max(len(data[w.take]) for w in windows_only)
        scored = [
            candidate("ensemble", w, "", len(names) / count + 0.5 * r / top, names)
            for (w, names, _), r in zip(ensemble, rarity)
        ]
        result += pick(sorted(scored, key=lambda c: -c.score), ensemble_count)

    # Drawn without looking at the detector's picks, so the comparison stays fair.
    # Seeded so sampling repeats; nothing here is security sensitive.
    rng = random.Random(config.seed)  # nosec B311
    pool = [candidate("random", w, t, 0.0, [t]) for t, items in sorted(solo.items()) for w, _ in items]
    rng.shuffle(pool)
    result += pick(pool, random_count)
    return result


def run(project: Path, config: Config, out: Path, say=print) -> list[Candidate]:
    sets = list(project.glob("*.als"))
    if len(sets) != 1:
        raise SystemExit(f"expected one .als in {project}, found {len(sets)}")
    paths = inventory.audio_files(project)
    samples = []
    for wanted in config.samples:
        matches = [k for k, p in paths.items() if wanted in (k, p.name)]
        if len(matches) != 1:
            raise SystemExit(f"sample {wanted!r} matches {len(matches)} files in {project}")
        samples += matches
    takes: dict[int, dict[str, str]] = defaultdict(dict)
    for key, placements in inventory.scenes(sets[0]).items():
        for scene, track in placements:
            if track not in config.exclude and key in paths and key not in samples:
                takes[scene][track] = key
    takes = {
        scene: tracks
        for scene, tracks in takes.items()
        if min(sf.info(paths[n]).duration for n in tracks.values()) >= MIN_TAKE_SECONDS
    }

    data, windows = {}, []
    for scene, tracks in sorted(takes.items()):
        data[scene] = {}
        for track, name in sorted(tracks.items()):
            say(f"analysing scene {scene}: {track}")
            data[scene][track] = features.cached(paths[name], out / "features")
        drivers = [t for t in config.percussion if t in tracks] or sorted(tracks)
        envelope = data[scene][drivers[0]].onset
        rows = [(start, bpm) for take, start, bpm in config.tempo if int(take) == scene]
        segments = (
            grid.manual_map(envelope, rows)
            if rows
            else grid.tempo_map(envelope, config.bpm_min, config.bpm_max)
        )
        for segment in segments:
            tempo = f"{segment.bpm} bpm ({segment.source})" if segment.bpm else "no grid"
            say(f"  {clock(segment.start)} to {clock(segment.end)}: {tempo}")
        windows += [
            Window(scene, *span)
            for span in grid.spans(segments, config.bars, config.fallback_seconds)
        ]

    if not data:
        raise SystemExit(f"no take of at least {MIN_TAKE_SECONDS} s found in {sets[0].name}")
    result = analyse(windows, data, takes, config)
    for key in samples:
        seconds = sf.info(paths[key]).duration
        track = paths[key].name.split(" ")[0]
        result.append(Candidate("sample", -1, track, 0.0, seconds, 0.0, None, None, key))
    write(result, out / "candidates.csv")
    return result


def clock(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{rest:02d}"


def write(candidates: list[Candidate], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="") as handle:
        writer = csv.DictWriter(
            handle, ["number", *(f.name for f in fields(Candidate))]
        )
        writer.writeheader()
        for number, item in enumerate(candidates, 1):
            writer.writerow({"number": number, **asdict(item)})


def read(path: Path) -> dict[int, Candidate]:
    if not path.exists():
        raise SystemExit(f"no candidates at {path}, run mine detect first")
    with path.open(newline="") as handle:
        return {
            int(row["number"]): Candidate(
                row["category"], int(row["take"]), row["track"], float(row["start"]),
                float(row["end"]), float(row["score"]),
                float(row["bpm"]) if row["bpm"] else None, row["bpm_source"] or None,
                row["files"],
            )
            for row in csv.DictReader(handle)
        }


def describe(number: int, item: Candidate) -> str:
    where = "sample" if item.take < 0 else f"scene {item.take}"
    tempo = f"{item.bpm:g} bpm" if item.bpm else "-"
    return (
        f"{number:4d}  {item.category:8} {item.track or f"{item.files.count(chr(124)) + 1} tracks":12} {where:8} "
        f"{clock(item.start)} to {clock(item.end)}  {tempo:9} score {item.score:g}"
    )
