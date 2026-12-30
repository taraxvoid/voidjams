"""List the audio in a Live project and check take alignment. Read-only."""

import gzip
import math
import xml.etree.ElementTree as ET  # nosec B405
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

FULL_SCALE = 0.9999
AUDIO_SUFFIXES = {".wav", ".aif", ".aiff", ".flac"}


@dataclass
class Entry:
    name: str
    track: str | None
    scene: int | None
    channels: int
    samplerate: int
    subtype: str
    frames: int
    peak: float
    full_scale_frames: int

    @property
    def seconds(self) -> float:
        return self.frames / self.samplerate


def load_set(als: Path) -> ET.Element:
    """Parse a Live set (gzipped XML). Only meant for your own projects."""
    return ET.fromstring(gzip.decompress(als.read_bytes()))  # nosec B314


def child(parent: ET.Element, path: str) -> ET.Element:
    """An element every Live set has, or an error naming the one that is missing."""
    found = parent.find(path)
    if found is None:
        raise ValueError(f"unexpected Live set format: no {path} in {parent.tag}")
    return found


def value(parent: ET.Element, path: str) -> str:
    return child(parent, path).attrib["Value"]


def audio_files(project: Path) -> dict[str, Path]:
    """Every audio file, keyed by its path inside the project."""
    return {
        path.relative_to(project).as_posix(): path
        for path in sorted(project.rglob("*"))
        if path.suffix.lower() in AUDIO_SUFFIXES and not path.name.startswith("._")
    }


def scenes(als: Path) -> dict[str, list[tuple[int, str]]]:
    """Map a project-relative path to each (scene, track) that plays it."""
    root = load_set(als)
    found: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for track in child(root, "LiveSet/Tracks"):
        slots = track.find("DeviceChain/MainSequencer/ClipSlotList")
        if slots is None:
            continue
        name = value(track, "Name/EffectiveName")
        for index, slot in enumerate(slots):
            for clip in slot.iter("AudioClip"):
                path = value(clip, "SampleRef/FileRef/RelativePath")
                if (index, name) not in found[path]:
                    found[path].append((index, name))
    return found


def levels(path: Path) -> tuple[float, int]:
    """Peak sample value and count of frames at full scale, streamed in blocks."""
    peak, hot = 0.0, 0
    with sf.SoundFile(path) as audio:
        for block in audio.blocks(blocksize=1 << 18, dtype="float32", always_2d=True):
            loudest = np.abs(block).max(axis=1)
            peak = max(peak, float(loudest.max()))
            hot += int((loudest >= FULL_SCALE).sum())
    return peak, hot


def scan(project: Path) -> list[Entry]:
    sets = list(project.glob("*.als"))
    if len(sets) > 1:
        raise SystemExit(f"more than one .als in {project}, expected at most one")
    placed = scenes(sets[0]) if sets else {}
    entries = []
    for key, path in audio_files(project).items():
        info = sf.info(path)
        peak, hot = levels(path)
        for scene, track in placed.get(key) or [(None, None)]:
            entries.append(
                Entry(
                    path.name,
                    track,
                    scene,
                    info.channels,
                    info.samplerate,
                    info.subtype,
                    info.frames,
                    peak,
                    hot,
                )
            )
    return entries


def alignment(entries: list[Entry]) -> dict[int, bool]:
    """Per scene, whether every file has the same length and sample rate."""
    shapes: dict[int, set] = defaultdict(set)
    for entry in entries:
        if entry.scene is not None:
            shapes[entry.scene].add((entry.frames, entry.samplerate))
    return {scene: len(found) == 1 for scene, found in sorted(shapes.items())}


def clock(seconds: float) -> str:
    minutes, rest = divmod(seconds, 60)
    return f"{int(minutes):3d}:{rest:06.3f}"


def report(entries: list[Entry]) -> str:
    lines = [
        f"{'scene':5} {'track':12} {'ch':>2} {'rate':>6} {'format':7} "
        f"{'length':>10} {'peak dB':>7} {'at max':>7}  file"
    ]
    order = sorted(
        entries,
        key=lambda e: (e.scene is None, e.scene or 0, (e.track or "").lower(), e.name),
    )
    for e in order:
        scene = "-" if e.scene is None else str(e.scene)
        peak = f"{20 * math.log10(e.peak):7.1f}" if e.peak else "   -inf"
        lines.append(
            f"{scene:5} {e.track or '-':12} {e.channels:2d} {e.samplerate:6d} "
            f"{e.subtype:7} {clock(e.seconds):>10} {peak} {e.full_scale_frames:7d}  {e.name}"
        )
    lines.append("\nAlignment (a scene is one launch point in the Live set):")
    for scene, aligned in alignment(entries).items():
        rows = [e for e in entries if e.scene == scene]
        state = "equal lengths" if aligned else "LENGTHS DIFFER"
        longest = clock(max(e.seconds for e in rows)).strip()
        lines.append(f"  scene {scene}: {len(rows)} files, {longest}, {state}")
    loose = sum(1 for e in entries if e.scene is None)
    lines.append(f"  not in any scene: {loose} files")
    return "\n".join(lines)
