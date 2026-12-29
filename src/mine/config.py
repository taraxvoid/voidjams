"""Settings for a session, read from an optional TOML file."""

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass
class Config:
    percussion: list[str] = field(default_factory=lambda: ["Digitakt"])
    exclude: list[str] = field(default_factory=lambda: ["Vocals"])
    # Audio file names to offer whole, as individual samples.
    samples: list[str] = field(default_factory=list)
    bars: int = 8
    fallback_seconds: float = 15.0
    bpm_min: float = 100.0
    bpm_max: float = 140.0
    # [scene, start second, bpm] rows. A scene listed here skips estimation.
    tempo: list[list[float]] = field(default_factory=list)
    # Per-track active threshold in dBFS, overriding the computed one.
    thresholds: dict[str, float] = field(default_factory=dict)
    min_ensemble_tracks: int = 4
    candidates: int = 300
    ensemble_share: float = 0.3
    random_share: float = 0.1
    percussion_weight: float = 0.5
    seed: int = 1


def load(path: Path | None) -> Config:
    if path is None:
        return Config()
    data = tomllib.loads(path.read_text())
    unknown = set(data) - {f.name for f in fields(Config)}
    if unknown:
        raise SystemExit(f"unknown settings in {path}: {', '.join(sorted(unknown))}")
    config = Config(**data)
    for name in ("fallback_seconds", "bars", "bpm_min", "candidates"):
        value = getattr(config, name)
        if not 0 < value < float("inf"):
            raise SystemExit(f"{name} must be above zero in {path}")
    if config.bpm_max < config.bpm_min:
        raise SystemExit(f"bpm_max is below bpm_min in {path}")
    return config
