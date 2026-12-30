"""Tempo over time and the bar grid used to snap candidate boundaries."""

from dataclasses import dataclass

import numpy as np

from mine.features import FPS

WINDOW = 30
STEP = 15
MIN_CONFIDENCE = 0.12
MIN_WINDOWS = 4


@dataclass
class Segment:
    start: float
    end: float
    bpm: float | None  # None when the grid cannot be trusted
    downbeat: float = 0.0
    source: str = "estimated"


def estimate_bpm(envelope: np.ndarray, low: float, high: float) -> tuple[float, float]:
    """Best tempo in [low, high] and its confidence, by comb autocorrelation."""
    env = envelope - envelope.mean()
    n = len(env)
    spectrum = np.fft.rfft(env, 2 * n)
    corr = np.fft.irfft(spectrum * np.conj(spectrum))[:n]
    if corr[0] <= 0:
        return 0.0, 0.0
    corr = corr / corr[0] * n / (n - np.arange(n))
    lags = np.arange(n)
    beats = np.arange(1, 17)
    grid = np.arange(low, high + 0.05, 0.1)
    scores = [np.interp(beats * 60 / bpm * FPS, lags, corr).mean() for bpm in grid]
    best = int(np.argmax(scores))
    return float(grid[best]), float(scores[best])


def downbeat(envelope: np.ndarray, offset: float, bpm: float) -> float:
    """First downbeat in seconds: best beat phase, then the strongest beat of four."""
    period = 60 / bpm * FPS
    frames = np.arange(len(envelope))

    def strength(phase: float, step: float) -> float:
        at = np.arange(phase, len(envelope) - 1, step)
        return float(np.interp(at, frames, envelope).mean()) if len(at) else 0.0

    beat = max(np.arange(0, period, 0.5), key=lambda p: strength(p, period))
    first = max((beat + k * period for k in range(4)), key=lambda p: strength(p, 4 * period))
    return offset + first / FPS


def tempo_map(envelope: np.ndarray, low: float, high: float) -> list[Segment]:
    """Runs of steady tempo in an onset envelope. Gaps get an untrusted segment."""
    seconds = len(envelope) / FPS
    runs: list[list] = []  # [start, end, [bpm, ...]]
    for start in range(0, int(seconds) - WINDOW + 1, STEP):
        chunk = envelope[int(start * FPS) : int((start + WINDOW) * FPS)]
        bpm, confidence = estimate_bpm(chunk, low, high)
        if confidence < MIN_CONFIDENCE:
            continue
        last = runs[-1] if runs else None
        if last and abs(np.median(last[2]) - bpm) <= 0.6 and start <= last[1] + STEP:
            last[1] = start + WINDOW
            last[2].append(bpm)
        else:
            runs.append([start, start + WINDOW, [bpm]])

    segments: list[Segment] = []
    cursor = 0.0
    for start, end, found in runs:
        if len(found) < MIN_WINDOWS:
            continue
        start = max(float(start), cursor)
        if start > cursor:
            segments.append(Segment(cursor, start, None))
        bpm = round(float(np.median(found)) * 2) / 2
        chunk = envelope[int(start * FPS) : int(end * FPS)]
        segments.append(Segment(start, float(end), bpm, downbeat(chunk, start, bpm)))
        cursor = float(end)
    if cursor < seconds:
        segments.append(Segment(cursor, seconds, None))
    return segments


def manual_map(envelope: np.ndarray, rows: list[tuple[float, float]]) -> list[Segment]:
    """Segments from [start second, bpm] rows set by hand."""
    seconds = len(envelope) / FPS
    rows = sorted(rows)
    if rows and not 0 <= rows[0][0] <= rows[-1][0] < seconds:
        raise SystemExit(f"tempo rows must start within the {seconds:.0f} s take")
    if any(bpm <= 0 for _, bpm in rows):
        raise SystemExit("tempo rows need a bpm above zero")
    segments = []
    if rows and rows[0][0] > 0:
        segments.append(Segment(0.0, rows[0][0], None))
    for i, (start, bpm) in enumerate(rows):
        end = rows[i + 1][0] if i + 1 < len(rows) else seconds
        chunk = envelope[int(start * FPS) : int(end * FPS)]
        segments.append(Segment(start, end, bpm, downbeat(chunk, start, bpm), "set"))
    return segments


def spans(segments: list[Segment], bars: int, fallback: float) -> list[tuple]:
    """Candidate windows as (start, end, bpm, source), stepping a quarter length."""
    found = []
    for segment in segments:
        if segment.bpm:
            bar = 4 * 60 / segment.bpm
            length, step = bars * bar, max(1, bars // 4) * bar
            first = segment.downbeat
        else:
            length, step, first = fallback, fallback / 2, segment.start
        source = segment.source if segment.bpm else None
        i = 0
        while first + i * step + length <= segment.end + 1e-6:
            start = first + i * step
            found.append((start, start + length, segment.bpm, source))
            i += 1
    return found
