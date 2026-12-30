import gzip

import numpy as np
import pytest
import soundfile as sf

from mine import inventory

RATE = 8000


def write(path, samples):
    sf.write(path, samples, RATE, subtype="PCM_24")


def live_set(path, tracks):
    """Minimal .als: tracks maps a track name to one file name (or None) per scene."""
    xml = ""
    for name, files in tracks.items():
        slots = "".join(
            f'<ClipSlot><AudioClip><SampleRef><FileRef><RelativePath Value="{f}"/>'
            "</FileRef></SampleRef></AudioClip></ClipSlot>"
            if f
            else "<ClipSlot/>"
            for f in files
        )
        xml += (
            f'<AudioTrack><Name><EffectiveName Value="{name}"/></Name><DeviceChain>'
            f"<MainSequencer><ClipSlotList>{slots}</ClipSlotList></MainSequencer>"
            "</DeviceChain></AudioTrack>"
        )
    path.write_bytes(
        gzip.compress(f"<Ableton><LiveSet><Tracks>{xml}</Tracks></LiveSet></Ableton>".encode())
    )


def test_scenes_and_alignment(tmp_path):
    for name, seconds in [("a1", 1), ("b1", 1), ("a2", 2), ("b2", 1), ("stray", 1)]:
        write(tmp_path / f"{name}.wav", np.zeros(RATE * seconds))
    live_set(tmp_path / "set.als", {"A": ["a1.wav", "a2.wav"], "B": ["b1.wav", "b2.wav"]})

    entries = inventory.scan(tmp_path)

    assert inventory.alignment(entries) == {0: True, 1: False}
    assert [e.name for e in entries if e.scene is None] == ["stray.wav"]
    assert "LENGTHS DIFFER" in inventory.report(entries)


def test_full_scale_frames_counted(tmp_path):
    samples = np.zeros((RATE, 2))
    samples[10:13, 1] = -1.0
    write(tmp_path / "hot.wav", samples)

    (entry,) = inventory.scan(tmp_path)

    assert entry.full_scale_frames == 3
    assert entry.peak == 1.0


def test_unknown_set_format_names_what_is_missing(tmp_path):
    (tmp_path / "set.als").write_bytes(gzip.compress(b"<Ableton><LiveSet/></Ableton>"))

    with pytest.raises(ValueError, match="no LiveSet/Tracks in Ableton"):
        inventory.scenes(tmp_path / "set.als")
