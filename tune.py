import marimo

__generated_with = "0.26.1"
app = marimo.App(width="medium")

with app.setup(hide_code=True):
    import dataclasses
    import io
    import json
    import shutil
    import tomllib
    from collections import Counter, defaultdict
    from html import escape
    from pathlib import Path

    import marimo as mo
    import numpy as np
    import soundfile as sf

    from mine import config, detect, features, inventory, play


@app.cell(hide_code=True)
def _():
    mo.md("""
    # Tune mine detect

    1. Set each track's active threshold so the shading covers the parts you hear as playing.
    2. Change how clips are picked, and see which picks that adds or drops.
    3. Tick clips in the table to hear them.
    4. Write the settings to `mine.toml`, then run `mine detect`.

    Every change re-runs the real detector on cached features. Nothing is saved until step 4.
    """)


@app.cell(hide_code=True)
def _():
    root = mo.notebook_dir()
    out = root / ".mine"
    settings_path = root / "mine.toml"
    _projects = {p.parent.name: p.parent for p in sorted(root.glob("raw/*/*.als"))}
    mo.stop(not _projects, mo.callout("No Live project found in `raw/`.", kind="danger"))
    project_pick = mo.ui.dropdown(_projects, value=next(iter(_projects)), label="Live project")
    reload_settings = mo.ui.button(label="Reload mine.toml")
    mo.hstack([project_pick, reload_settings], justify="start", align="end")
    return out, project_pick, reload_settings, root, settings_path


@app.cell(hide_code=True)
def _(out, project_pick, reload_settings, settings_path):
    reload_settings
    project = project_pick.value
    base = config.load(settings_path if settings_path.exists() else None)
    paths = inventory.audio_files(project)
    pan = play.pans(project)


    def _load_levels():
        """Loudness per second for every long take, as {take: {track: dB array}}."""
        placed = inventory.scenes(next(project.glob("*.als")))
        skip = {k for k, p in paths.items() if k in base.samples or p.name in base.samples}
        takes = defaultdict(dict)
        for key, placements in placed.items():
            for take, track in placements:
                if track not in base.exclude and key in paths and key not in skip:
                    takes[take][track] = paths[key]
        takes = {
            take: tracks
            for take, tracks in sorted(takes.items())
            if min(sf.info(p).duration for p in tracks.values()) >= detect.MIN_TAKE_SECONDS
        }
        return {
            take: {t: features.cached(p, out / "features").db for t, p in sorted(tracks.items())}
            for take, tracks in takes.items()
        }


    with mo.status.spinner("Reading features (the first run on a new session takes minutes)"):
        levels = _load_levels()

    _by_track = defaultdict(list)
    for _tracks in levels.values():
        for _track, _db in _tracks.items():
            _by_track[_track].append(_db)
    _unset = dataclasses.replace(base, thresholds={})
    auto_limits = detect.thresholds(_by_track, _unset)
    start_limits = {t: round(base.thresholds.get(t, v)) for t, v in sorted(auto_limits.items())}

    mo.md(
        f"Starting from {'`mine.toml`' if settings_path.exists() else 'the built-in defaults (no `mine.toml` yet)'}. "
        f"{len(levels)} takes, {len(auto_limits)} tracks. Left out: {', '.join(base.exclude) or 'nothing'}."
    )
    return auto_limits, base, levels, pan, paths, project, start_limits


@app.cell(hide_code=True)
def _(levels, start_limits):
    _longest = max(levels, key=lambda t: max(len(db) for db in levels[t].values()))
    _takes = {
        f"scene {t} ({detect.clock(max(len(db) for db in tracks.values()))})": t
        for t, tracks in levels.items()
    }
    take_pick = mo.ui.dropdown(
        _takes, value=next(k for k, v in _takes.items() if v == _longest), label="Take"
    )
    limits = mo.ui.dictionary(
        {
            t: mo.ui.slider(-100, 0, 1, value=v, debounce=True, show_value=True, label="dBFS")
            for t, v in start_limits.items()
        }
    )
    return limits, take_pick


@app.function(hide_code=True)
def to_toml(settings):
    """The settings that differ from mine's defaults, as mine.toml text."""

    def value(v):
        if isinstance(v, dict):
            return "{ " + ", ".join(f"{json.dumps(k)} = {value(x)}" for k, x in v.items()) + " }"
        if isinstance(v, list):
            return "[" + ", ".join(value(x) for x in v) + "]"
        return json.dumps(v, ensure_ascii=False)

    default = config.Config()
    return "".join(
        f"{f.name} = {value(getattr(settings, f.name))}\n"
        for f in dataclasses.fields(settings)
        if getattr(settings, f.name) != getattr(default, f.name)
    )


@app.class_definition(hide_code=True)
class Timeline:
    """Small inline SVG charts that share one time axis."""

    WIDTH = 760
    STYLE = """<style>
    .tl { --s1:#257de0; --s2:#f47230; --s3:#00b894; --ink:#191919; --ink2:#666; --rule:#c2c2c2;
          display:block; width:100%; height:auto; font:11px system-ui,sans-serif; }
    .dark .tl { --s1:#338ced; --s2:#e76624; --s3:#00a888; --ink:#efefef; --ink2:#9c9c9c; --rule:#474747; }
    .tl text { fill:var(--ink2); font-variant-numeric:tabular-nums; }
    .tl .hit { fill:transparent; } .tl .hit:hover { fill:var(--ink); fill-opacity:.12; }
    .tl .pick:hover { stroke:var(--ink); stroke-width:1.5; }
    </style>"""

    def __init__(self, seconds):
        self.seconds = max(seconds, 1)

    def x(self, second):
        return round(second / self.seconds * self.WIDTH, 1)

    def svg(self, height, body, label):
        return mo.Html(
            f'{self.STYLE}<svg class="tl" viewBox="0 0 {self.WIDTH} {height}" role="img" '
            f'aria-label="{escape(label)}">{body}</svg>'
        )

    def axis(self):
        step = next(s for s in (15, 30, 60, 120, 300, 600, 900, 1800, 3600) if self.seconds / s <= 9)
        marks = "".join(
            f'<line x1="{self.x(s)}" x2="{self.x(s)}" y1="0" y2="4" stroke="var(--rule)"/>'
            f'<text x="{self.x(s)}" y="16" text-anchor="{"start" if s == 0 else "middle"}">{detect.clock(s)}</text>'
            for s in range(0, int(self.seconds * 0.97), step)
        )
        return self.svg(20, f'<line x1="0" x2="{self.WIDTH}" y1="0.5" y2="0.5" stroke="var(--rule)"/>{marks}', "time axis")

    def loudness(self, name, db, limit, height=56, floor=-100):
        """Loudest second per slice, shaded where the track counts as playing."""
        y = lambda v: round((1 - (min(max(v, floor), 0) - floor) / -floor) * (height - 2) + 1, 1)
        edges = np.unique(np.linspace(0, len(db), min(len(db), 380) + 1).astype(int))
        slices = [(a, b, db[a:b]) for a, b in zip(edges[:-1], edges[1:])]
        shade, line = [], []
        for a, b, part in slices:
            if np.mean(part > limit) >= 0.5:
                if shade and shade[-1][1] == a:
                    shade[-1][1] = b
                else:
                    shade.append([a, b])
            line.append(f"{self.x((a + b) / 2)},{y(part.max())}")
        bands = "".join(
            f'<rect x="{self.x(a)}" width="{max(self.x(b) - self.x(a), 1):.1f}" y="0" height="{height}" '
            f'fill="var(--s1)" fill-opacity=".18"/>'
            for a, b in shade
        )
        hits = []
        for group in range(0, len(slices), 3):
            some = slices[group : group + 3]
            a, b = some[0][0], some[-1][1]
            part = db[a:b]
            hits.append(
                f'<rect class="hit" x="{self.x(a)}" width="{self.x(b) - self.x(a):.1f}" y="0" height="{height}">'
                f"<title>{detect.clock(a)} to {detect.clock(b)}: loudest {part.max():.0f} dB, "
                f"playing {np.mean(part > limit):.0%} of the time</title></rect>"
            )
        body = (
            bands
            + f'<line x1="0" x2="{self.WIDTH}" y1="{y(limit)}" y2="{y(limit)}" stroke="var(--ink2)" '
            'stroke-width="1.5" stroke-dasharray="6 4"/>'
            + f'<polyline points="{" ".join(line)}" fill="none" stroke="var(--s1)" stroke-width="1.5" '
            'stroke-linejoin="round"/>'
            + "".join(hits)
        )
        return self.svg(height, body, f"{name} loudness over time, threshold {limit} dB")

    def picks(self, name, numbered, height=18):
        """One bar per picked clip."""
        color = {"ensemble": "--s1", "unique": "--s2", "random": "--s3"}
        bars = "".join(
            f'<rect class="pick" x="{self.x(c.start)}" width="{max(self.x(c.end) - self.x(c.start) - 1, 2):.1f}" '
            f'y="3" height="{height - 6}" rx="1" fill="var({color[c.category]})">'
            f"<title>#{n} {c.category}, {detect.clock(c.start)} to {detect.clock(c.end)}, score {c.score:g}</title></rect>"
            for n, c in numbered
        )
        rule = f'<line x1="0" x2="{self.WIDTH}" y1="{height - 0.5}" y2="{height - 0.5}" stroke="var(--rule)" stroke-opacity=".5"/>'
        return self.svg(height, rule + bars, f"{name}: {len(numbered)} picks")


@app.cell(hide_code=True, expand_output=True)
def _(auto_limits, levels, limits, take_pick):
    def _row(track, db):
        limit = limits.value[track]
        note = "automatic" if limit == round(auto_limits[track]) else f"automatic is {auto_limits[track]:.0f}"
        side = mo.vstack(
            [mo.md(f"**{track}**: playing {np.mean(db > limit):.0%} ({note})"), limits[track]], gap=0.2
        )
        return mo.hstack([side, timeline.loudness(track, db, limit)], widths=[1, 2.6], align="center", gap=1)


    timeline = Timeline(max(len(db) for db in levels[take_pick.value].values()))
    mo.vstack(
        [
            mo.md("## 1. When is each track playing?"),
            mo.md(
                "Line: loudness, from -100 to 0 dBFS. Dashed: the threshold. Shaded: counted as playing. "
                "A track joins an ensemble clip if it plays for half of it, and gets a solo clip if it plays for "
                "three quarters. Thresholds apply to every take."
            ),
            take_pick,
            *[_row(t, db) for t, db in levels[take_pick.value].items()],
            mo.hstack([mo.md(""), timeline.axis()], widths=[1, 2.6], gap=1),
        ]
    )
    return (timeline,)


@app.cell(hide_code=True)
def _(base, levels):
    _bars = sorted({2, 4, 8, 16, 32, base.bars})
    _most = max(len(t) for t in levels.values())
    pickers = mo.ui.dictionary(
        {
            "bars": mo.ui.dropdown({str(b): b for b in _bars}, value=str(base.bars), label="Bars per clip"),
            "min_ensemble_tracks": mo.ui.slider(
                1, max(_most, base.min_ensemble_tracks), 1, value=base.min_ensemble_tracks,
                debounce=True, show_value=True, label="Fewest tracks in an ensemble clip",
            ),
            "candidates": mo.ui.number(
                10, max(2000, base.candidates), 10, value=base.candidates, debounce=True, label="Clips to pick"
            ),
            "ensemble_share": mo.ui.slider(
                0, 1, 0.05, value=base.ensemble_share, debounce=True, show_value=True, label="Ensemble share"
            ),
            "random_share": mo.ui.slider(
                0, 1, 0.05, value=base.random_share, debounce=True, show_value=True, label="Random share"
            ),
            "percussion_weight": mo.ui.slider(
                0, 2, 0.1, value=base.percussion_weight, debounce=True, show_value=True, label="Percussion weight"
            ),
        }
    )
    mo.vstack(
        [
            mo.md("## 2. How are clips picked?"),
            mo.hstack([pickers["bars"], pickers["min_ensemble_tracks"], pickers["candidates"]], justify="start", gap=2, wrap=True),
            mo.hstack([pickers["ensemble_share"], pickers["random_share"], pickers["percussion_weight"]], justify="start", gap=2, wrap=True),
            mo.md("What is left after the ensemble and random shares goes to clips that are unusual for their track."),
        ]
    )
    return (pickers,)


@app.cell(hide_code=True)
def _(base, limits, pickers, start_limits):
    mo.stop(
        pickers.value["ensemble_share"] + pickers.value["random_share"] > 1 + 1e-9,
        mo.callout("The ensemble and random shares add up to more than 1. Lower one of them.", kind="warn"),
    )
    # Keep the exact automatic threshold for any slider left where it started.
    tuned = dataclasses.replace(
        base,
        **pickers.value,
        thresholds={
            **{t: v for t, v in base.thresholds.items() if t not in limits.value},
            **{
                t: base.thresholds.get(t, v) if v == start_limits[t] else v
                for t, v in limits.value.items()
                if t in base.thresholds or v != start_limits[t]
            },
        },
    )
    return (tuned,)


@app.cell(hide_code=True)
def _(base, out, project):
    def unmatched(clips, others):
        """Clips with no counterpart in others: same kind and track, mostly the same music."""
        return [
            c
            for c in clips
            if not any(
                (c.category, c.track) == (o.category, o.track)
                and (c.files == o.files if c.category == "sample" else detect.overlap(c, o) > 0.5)
                for o in others
            )
        ]


    baseline = detect.run(project, base, out, say=lambda _: None)
    return baseline, unmatched


@app.cell(hide_code=True)
def _(baseline, out, project, tuned, unmatched):
    detect_log = []
    found = detect.run(project, tuned, out, say=detect_log.append)
    # Random clips are redrawn whenever the pool changes, so they would only add noise here.
    _kept = [c for c in found if c.category != "random"]
    _saved = [c for c in baseline if c.category != "random"]
    _added = {id(c) for c in unmatched(_kept, _saved)}
    new_picks = {n for n, c in enumerate(found, 1) if id(c) in _added}
    _dropped = len(unmatched(_saved, _kept))
    _counts = Counter(c.category for c in found)
    _scenes = []
    for _line in detect_log:
        if _line.startswith("analysing"):
            _scene = _line.split(":")[0].removeprefix("analysing ")
        else:
            _scenes.append(f"{_scene}{_line}")
    mo.vstack(
        [
            mo.hstack(
                [
                    mo.stat(len(found), label="Clips picked"),
                    *[mo.stat(_counts.get(k, 0), label=k.capitalize()) for k in ("ensemble", "unique", "random", "sample") if k != "sample" or _counts.get(k)],
                    mo.stat(len(new_picks), label="Added", caption="against saved settings"),
                    mo.stat(_dropped, label="Dropped", caption="against saved settings"),
                ],
                widths="equal",
            ),
            mo.md(
                "Added and dropped leave out random clips, and count a clip as the same if it mostly overlaps one "
                "of the same category and track."
            ),
            mo.accordion({"Tempo used for the bar grid": mo.plain_text("\n".join(_scenes))}),
        ]
    )
    return found, new_picks


@app.cell(hide_code=True, expand_output=True)
def _(found, levels, take_pick, timeline):
    def _lane(name, wanted):
        numbered = [(n, c) for n, c in enumerate(found, 1) if c.take == take_pick.value and wanted(c)]
        return mo.hstack(
            [mo.md(f"{name}: {len(numbered)}"), timeline.picks(name, numbered)],
            widths=[1, 2.6], align="center", gap=1,
        )


    _key = "".join(
        f'<span style="display:inline-flex;align-items:center;gap:6px;margin-right:16px">'
        f'<svg class="tl" style="width:10px;height:10px" viewBox="0 0 10 10"><rect width="10" height="10" rx="2" fill="var({v})"/></svg>{k}</span>'
        for k, v in (("ensemble", "--s1"), ("unique", "--s2"), ("random", "--s3"))
    )
    mo.vstack(
        [
            mo.md(f"### Where the picks land in {take_pick.selected_key}"),
            mo.Html(f'{Timeline.STYLE}<div style="display:flex;flex-wrap:wrap">{_key}</div>'),
            _lane("Ensemble", lambda c: c.category == "ensemble"),
            *[_lane(t, lambda c, t=t: c.track == t) for t in levels[take_pick.value]],
            mo.hstack([mo.md(""), timeline.axis()], widths=[1, 2.6], gap=1),
        ],
        gap=0.2,
    )


@app.cell(hide_code=True)
def _(start_limits):
    show_category = mo.ui.multiselect(["ensemble", "unique", "random", "sample"], label="Category")
    show_track = mo.ui.multiselect(list(start_limits), label="Track")
    show_new = mo.ui.checkbox(label="Only clips added by these settings")
    mo.vstack(
        [
            mo.md("## 3. Listen"),
            mo.hstack([show_category, show_track, show_new], justify="start", align="end", gap=2, wrap=True),
        ]
    )
    return show_category, show_new, show_track


@app.cell(hide_code=True)
def _(found, new_picks, project, show_category, show_new, show_track):
    def _tracks(c):
        names = {k: t for t, k in _names[c.take].items()} if c.take in _names else {}
        return [names.get(k, k) for k in c.files.split("|")] if c.category == "ensemble" else [c.track]


    _names = defaultdict(dict)
    for _key, _placed in inventory.scenes(next(project.glob("*.als"))).items():
        for _take, _track in _placed:
            _names[_take][_track] = _key

    _rows = [
        {
            "clip": n,
            "category": c.category,
            "tracks": ", ".join(_tracks(c)),
            "scene": "-" if c.take < 0 else str(c.take),
            "start": detect.clock(c.start),
            "seconds": round(c.end - c.start, 1),
            "bpm": f"{c.bpm:g}" if c.bpm else "-",
            "score": c.score,
            "added": "yes" if n in new_picks else "",
        }
        for n, c in enumerate(found, 1)
        if (not show_category.value or c.category in show_category.value)
        and (not show_track.value or set(show_track.value) & set(_tracks(c)))
        and (not show_new.value or n in new_picks)
    ]
    clip_table = mo.ui.table(
        _rows, selection="multi", page_size=12, show_column_summaries=False, show_data_types=False,
        label="Tick clips to load players below. Scores only compare within one category and track.",
    ) if _rows else None
    clip_table if _rows else mo.callout("No clips match these filters.", kind="neutral")
    return (clip_table,)


@app.cell(hide_code=True)
def _(clip_table, found, pan, paths):
    def _player(row):
        clip = found[row["clip"] - 1]
        keys = clip.files.split("|")
        samples, rate = play.mix([paths[k] for k in keys], clip.start, clip.end, [pan.get(k, 0.0) for k in keys])
        wav = io.BytesIO()
        sf.write(wav, samples, rate, format="WAV", subtype="PCM_16")
        title = f"**#{row['clip']} {row['category']}**, {row['tracks']}, scene {row['scene']} at {row['start']}"
        return mo.vstack([mo.md(title), mo.audio(wav.getvalue(), width="100%")], gap=0.2)


    mo.stop(clip_table is None or not clip_table.value, mo.md("*No clips ticked.*"))
    _shown = clip_table.value[:8]
    mo.vstack(
        [
            mo.md("Level-matched previews, the same mix `mine play` makes."),
            *[_player(r) for r in _shown],
            *([mo.md(f"Showing the first 8 of {len(clip_table.value)} ticked clips.")] if len(clip_table.value) > 8 else []),
        ]
    )


@app.cell(hide_code=True)
def _(base, tuned):
    toml_text = to_toml(tuned)
    # The file must read back as exactly the settings used above.
    assert config.Config(**tomllib.loads(toml_text)) == tuned
    write_settings = mo.ui.run_button(label="Write mine.toml", disabled=tuned == base)
    mo.vstack(
        [
            mo.md("## 4. Keep these settings"),
            mo.md(f"```toml\n{toml_text or '# all defaults'}\n```"),
            write_settings,
            mo.md(
                "Same as the saved settings, nothing to write."
                if tuned == base
                else "Replaces `mine.toml`, comments included. The old file is kept as `.mine/mine.toml.bak`."
            ),
        ]
    )
    return toml_text, write_settings


@app.cell(hide_code=True)
def _(out, project, root, settings_path, toml_text, write_settings):
    mo.stop(not write_settings.value)
    if settings_path.exists():
        shutil.copy2(settings_path, out / "mine.toml.bak")
    settings_path.write_text(toml_text)
    mo.vstack(
        [
            mo.md("Wrote `mine.toml`. To save these picks as the numbered list, run this in the repo:"),
            mo.md(f'```\nuv run mine detect "{project.relative_to(root)}"\n```'),
            mo.md("Then press **Reload mine.toml** at the top to compare against the new settings."),
        ]
    )


if __name__ == "__main__":
    app.run()
