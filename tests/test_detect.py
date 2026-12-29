import numpy as np
import pytest
import soundfile as sf
from test_inventory import live_set

from mine import config as settings
from mine import detect, features, grid, inventory, play
from mine.config import Config

RATE = 24000


def tone(freq, seconds):
    t = np.arange(int(RATE * seconds)) / RATE
    return 0.3 * np.sin(2 * np.pi * freq * t)


def clicks(bpm, seconds):
    out = np.zeros(int(RATE * seconds))
    burst = np.random.default_rng(0).uniform(-0.5, 0.5, 240)
    for at in np.arange(0, seconds - 0.1, 60 / bpm):
        out[int(at * RATE) : int(at * RATE) + len(burst)] = burst
    return out


def test_tempo_from_clicks(tmp_path):
    sf.write(tmp_path / "c.wav", clicks(120, 120), RATE)
    envelope = detect.features.compute(tmp_path / "c.wav").onset

    (segment,) = [s for s in grid.tempo_map(envelope, 100, 140) if s.bpm]

    assert segment.bpm == 120


def test_planted_one_off_surfaces_first(tmp_path):
    # Twelve minutes-in-miniature of one repeating figure, with one odd passage.
    figure = np.concatenate([tone(220, 2), tone(330, 2)])
    music = np.tile(figure, 60)
    music[100 * RATE : 116 * RATE] = np.tile(
        np.concatenate([tone(987, 0.25), np.zeros(RATE // 4)]), 32
    )
    sf.write(tmp_path / "synth.wav", music, RATE, subtype="PCM_24")
    live_set(tmp_path / "set.als", {"Synth": ["synth.wav"]})
    config = Config(candidates=10, random_share=0.2, ensemble_share=0.0)

    found = detect.run(tmp_path, config, tmp_path / "out", say=lambda _: None)

    unique = [c for c in found if c.category == "unique"]
    assert unique[0].start < 116 and unique[0].end > 100
    assert sum(c.category == "random" for c in found) == 2
    assert detect.read(tmp_path / "out" / "candidates.csv")[1] == found[0]


def test_preview_is_level_matched_and_source_untouched(tmp_path):
    sf.write(tmp_path / "quiet.wav", tone(220, 2) * 0.05, RATE, subtype="PCM_24")
    before = (tmp_path / "quiet.wav").read_bytes()

    samples, _ = play.mix([tmp_path / "quiet.wav"], 0, 2)

    assert abs(20 * np.log10(np.sqrt(np.mean(samples**2))) + 18) < 0.5
    assert (tmp_path / "quiet.wav").read_bytes() == before


def test_onset_clock_does_not_drift_across_blocks(tmp_path):
    sf.write(tmp_path / "long.wav", np.zeros(RATE * 600), RATE)

    envelope = features.compute(tmp_path / "long.wav").onset

    assert len(envelope) == round(600 * features.FPS)


def test_takes_with_different_tracks(tmp_path):
    for name, freq in [("a", 220), ("b", 330), ("c", 440)]:
        sf.write(tmp_path / f"{name}.wav", tone(freq, 60), RATE)
    live_set(tmp_path / "set.als", {"A": ["a.wav", "a.wav"], "B": ["b.wav", None], "C": [None, "c.wav"]})
    config = Config(min_ensemble_tracks=2, candidates=10)

    found = detect.run(tmp_path, config, tmp_path / "out", say=lambda _: None)

    assert {c.take for c in found if c.category == "ensemble"} == {0, 1}
    assert [e.scene for e in inventory.scan(tmp_path) if e.name == "a.wav"] == [0, 1]


def test_same_name_in_two_folders_stays_distinct(tmp_path):
    for folder in ("one", "two"):
        (tmp_path / folder).mkdir()
        sf.write(tmp_path / folder / "x.wav", tone(220, 1), RATE)

    assert list(inventory.audio_files(tmp_path)) == ["one/x.wav", "two/x.wav"]


def test_preview_mixes_mismatched_rates_and_lengths(tmp_path):
    sf.write(tmp_path / "slow.wav", tone(220, 2), RATE)
    sf.write(tmp_path / "fast.wav", np.zeros(48000), 48000)

    samples, rate = play.mix([tmp_path / "slow.wav", tmp_path / "fast.wav"], 0, 2)

    assert (rate, len(samples)) == (48000, 96000)


def test_bad_settings_are_rejected(tmp_path):
    (tmp_path / "bad.toml").write_text("fallback_seconds = 0\n")

    with pytest.raises(SystemExit):
        settings.load(tmp_path / "bad.toml")
    with pytest.raises(SystemExit):
        grid.manual_map(np.zeros(int(60 * features.FPS)), [(0, 120), (90, 130)])
