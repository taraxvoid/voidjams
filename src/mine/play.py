"""Audition candidates with afplay. Only temporary level-matched copies are made."""

import math
import subprocess  # nosec B404
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from mine.detect import Candidate
from mine.inventory import load_set

TARGET_DB = -18.0
CEILING_DB = -1.0
MAX_GAIN_DB = 40.0
FADE_SECONDS = 0.02


def pans(project: Path) -> dict[str, float]:
    """Pan of each track in the Live set, keyed by the files it holds."""
    result = {}
    for als in project.glob("*.als"):
        root = load_set(als)
        for track in root.find("LiveSet/Tracks"):
            pan = track.find("DeviceChain/Mixer/Pan/Manual")
            for ref in track.iter("RelativePath"):
                if pan is not None:
                    result[Path(ref.get("Value")).name] = float(pan.get("Value"))
    return result


def mix(paths: list[Path], start: float, end: float, pan: dict[str, float]):
    """Stereo sum of one span, level-matched with a peak ceiling."""
    total, rate = None, None
    for path in paths:
        with sf.SoundFile(path) as audio:
            rate = audio.samplerate
            audio.seek(int(round(start * rate)))
            block = audio.read(int(round((end - start) * rate)), dtype="float32", always_2d=True)
        if block.shape[1] == 1:
            block = np.repeat(block, 2, axis=1)
        position = pan.get(path.name, 0.0)
        block = block * np.array([min(1.0, 1 - position), min(1.0, 1 + position)], "float32")
        total = block if total is None else total + block[: len(total)]
    rms = float(np.sqrt(np.mean(total**2)))
    peak = float(np.abs(total).max())
    if rms > 0:
        gain = min(TARGET_DB - 20 * math.log10(rms), MAX_GAIN_DB, CEILING_DB - 20 * math.log10(peak))
        total = total * 10 ** (gain / 20)
    ramp = np.linspace(0, 1, min(int(FADE_SECONDS * rate), len(total)), dtype="float32")[:, None]
    total[: len(ramp)] *= ramp
    total[len(total) - len(ramp) :] *= ramp[::-1]
    return total, rate


def play(project: Path, items: list[tuple[int, Candidate]], describe) -> None:
    paths = {p.name: p for p in project.rglob("*.wav") if not p.name.startswith("._")}
    pan = pans(project)
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "preview.wav"
        for number, item in items:
            print(describe(number, item), flush=True)
            samples, rate = mix(
                [paths[n] for n in item.files.split("|")], item.start, item.end, pan
            )
            sf.write(target, samples, rate, subtype="PCM_16")
            # Fixed program, argument list, and a temp file we just wrote.
            subprocess.run(["/usr/bin/afplay", str(target)], check=True)  # nosec B603
