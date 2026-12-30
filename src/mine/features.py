"""Per-track frame features, streamed in blocks and cached to disk."""

from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

VERSION = 2
RATE = 24000
HOP = 512
N_FFT = 2048
FPS = RATE / HOP
BLOCK_SECONDS = 60
PAD_SECONDS = 1


@dataclass
class Features:
    """One row per second, except `onset`, which has FPS values per second."""

    db: np.ndarray
    vectors: np.ndarray
    onset: np.ndarray


def _to_rate(samples: np.ndarray, source: int) -> np.ndarray:
    if source == RATE:
        return samples
    divisor = np.gcd(source, RATE)
    return resample_poly(samples, RATE // divisor, source // divisor).astype("float32")


def _block(samples: np.ndarray, lead: int, start: int, seconds: int):
    """Features for `seconds` whole seconds from `start`, `lead` samples in."""
    power = np.abs(librosa.stft(samples, n_fft=N_FFT, hop_length=HOP)) ** 2
    mel = librosa.power_to_db(librosa.feature.melspectrogram(S=power, sr=RATE), ref=1.0)
    onset = librosa.onset.onset_strength(S=mel, sr=RATE)
    chroma = librosa.feature.chroma_stft(S=power, sr=RATE, tuning=0.0)
    mfcc = librosa.feature.mfcc(S=mel, n_mfcc=13)
    centroid = librosa.feature.spectral_centroid(S=np.sqrt(power), sr=RATE)
    peaks = librosa.onset.onset_detect(onset_envelope=onset, sr=RATE, hop_length=HOP)

    def frame(second: int) -> int:
        return int(round((lead / RATE + second) * FPS))

    db, vectors = [], []
    for second in range(seconds):
        a, b = frame(second), frame(second + 1)
        chunk = samples[lead + second * RATE : lead + (second + 1) * RATE]
        db.append(10 * np.log10(np.mean(chunk**2) + 1e-12))
        vectors.append(
            np.concatenate(
                [
                    chroma[:, a:b].mean(axis=1),
                    mfcc[:, a:b].mean(axis=1),
                    [((peaks >= a) & (peaks < b)).sum(), centroid[0, a:b].mean()],
                ]
            )
        )
    # Count frames on the file's clock: a block is not a whole number of them,
    # and rounding each one alone would drift by most of a second per hour.
    count = round((start + seconds) * FPS) - round(start * FPS)
    envelope = onset[frame(0) : frame(0) + count]
    envelope = np.pad(envelope, (0, count - len(envelope)))
    return np.array(db), np.array(vectors), envelope


def compute(path: Path) -> Features:
    parts = []
    with sf.SoundFile(path) as audio:
        source = audio.samplerate
        total = audio.frames // source
        for start in range(0, total, BLOCK_SECONDS):
            seconds = min(BLOCK_SECONDS, total - start)
            before = min(PAD_SECONDS, start)
            audio.seek((start - before) * source)
            raw = audio.read(
                (before + seconds + PAD_SECONDS) * source, dtype="float32", always_2d=True
            )
            samples = _to_rate(raw.mean(axis=1), source)
            parts.append(_block(samples, before * RATE, start, seconds))
    if not parts:
        return Features(np.zeros(0), np.zeros((0, 27)), np.zeros(0))
    db, vectors, onset = (np.concatenate(p) for p in zip(*parts, strict=True))
    return Features(db, vectors.astype("float32"), onset.astype("float32"))


def cached(path: Path, cache: Path) -> Features:
    stat = path.stat()
    stamp = f"{VERSION}:{path.resolve()}:{stat.st_size}:{stat.st_mtime_ns}"
    target = cache / f"{path.stem}.npz"
    if target.exists():
        with np.load(target) as data:
            if str(data["stamp"]) == stamp:
                return Features(data["db"], data["vectors"], data["onset"])
    result = compute(path)
    cache.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        target, stamp=stamp, db=result.db, vectors=result.vectors, onset=result.onset
    )
    return result
