import numpy as np
import soundfile as sf
from test_inventory import live_set

from mine import detect, grid, play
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

    samples, _ = play.mix([tmp_path / "quiet.wav"], 0, 2, {})

    assert abs(20 * np.log10(np.sqrt(np.mean(samples**2))) + 18) < 0.5
    assert (tmp_path / "quiet.wav").read_bytes() == before
