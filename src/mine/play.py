"""Audition candidates with afplay. Only temporary level-matched copies are made."""

import math
import subprocess  # nosec B404
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

from mine.detect import Candidate
from mine.inventory import audio_files, child, load_set, value

TARGET_DB = -18.0
CEILING_DB = -1.0
MAX_GAIN_DB = 40.0
FADE_SECONDS = 0.02


def pans(project: Path) -> dict[str, float]:
    """Pan of each session clip's track, keyed by project-relative path."""
    result = {}
    for als in project.glob("*.als"):
        root = load_set(als)
        for track in child(root, "LiveSet/Tracks"):
            pan = track.find("DeviceChain/Mixer/Pan/Manual")
            slots = track.find("DeviceChain/MainSequencer/ClipSlotList")
            if pan is None or slots is None:
                continue
            for clip in slots.iter("AudioClip"):
                result[value(clip, "SampleRef/FileRef/RelativePath")] = float(pan.attrib["Value"])
    return result


def mix(paths: list[Path], start: float, end: float, pan: list[float] | None = None):
    """Stereo sum of one span, level-matched with a peak ceiling."""
    out_rate = max(sf.info(p).samplerate for p in paths)
    length = int(round((end - start) * out_rate))
    total = np.zeros((length, 2), "float32")
    for path, position in zip(paths, pan or [0.0] * len(paths), strict=True):
        with sf.SoundFile(path) as audio:
            rate = audio.samplerate
            audio.seek(int(round(start * rate)))
            block = audio.read(int(round((end - start) * rate)), dtype="float32", always_2d=True)
        if block.shape[1] == 1:
            block = np.repeat(block, 2, axis=1)
        block = block * np.array([min(1.0, 1 - position), min(1.0, 1 + position)], "float32")
        if rate != out_rate:
            block = resample_poly(block, out_rate, rate, axis=0).astype("float32")
        block = block[:length]
        total[: len(block)] += block
    rate = out_rate
    rms = float(np.sqrt(np.mean(total**2)))
    peak = float(np.abs(total).max())
    if rms > 0:
        gain = min(
            TARGET_DB - 20 * math.log10(rms), MAX_GAIN_DB, CEILING_DB - 20 * math.log10(peak)
        )
        total = total * 10 ** (gain / 20)
    ramp = np.linspace(0, 1, min(int(FADE_SECONDS * rate), len(total)), dtype="float32")[:, None]
    total[: len(ramp)] *= ramp
    total[len(total) - len(ramp) :] *= ramp[::-1]
    return total, rate


def play(project: Path, items: list[tuple[int, Candidate]], describe) -> None:
    paths = audio_files(project)
    pan = pans(project)
    with tempfile.TemporaryDirectory() as folder:
        target = Path(folder) / "preview.wav"
        for number, item in items:
            print(describe(number, item), flush=True)
            keys = item.files.split("|")
            samples, rate = mix(
                [paths[k] for k in keys], item.start, item.end, [pan.get(k, 0.0) for k in keys]
            )
            sf.write(target, samples, rate, subtype="PCM_16")
            # Fixed program, argument list, and a temp file we just wrote.
            subprocess.run(["/usr/bin/afplay", str(target)], check=True)  # nosec B603
