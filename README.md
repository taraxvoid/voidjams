# voidjams
Algorithmic tracks drawn from my jams - NOT AI SLOP

Finds clips worth keeping in multitrack performance recordings.

## Setup

```
uv sync
```

## Commands

List every audio file with its format, length and level, and check that the files
in each Live session scene have equal length. Source audio is only read.

```
uv run mine inventory "path/to/Live Project"
```

Find candidate clips. Settings come from `mine.toml` if present (see
`mine.example.toml`). Clips go into one SQLite file, `.mine/mine.db`, and cached
features into `.mine/features`. Running it again replaces the numbered list but
keeps every clip and its ID.

```
uv run mine detect "path/to/Live Project"
```

Listen to candidates by number, or filtered by category and track. Ctrl-C stops.
Playback uses temporary level-matched copies.

```
uv run mine play "path/to/Live Project" 12 57 203
uv run mine play "path/to/Live Project" --category unique --track TD3 --limit 5
```

Tune the settings by eye and ear in a [marimo](https://marimo.io) notebook. It
looks for Live projects in `raw/`, re-picks clips as you move the controls, plays
them, and writes `mine.toml` when you ask it to.

```
uv run --with marimo marimo edit tune.py
```

Tempo is estimated from the percussion track and can drift from the truth. Set it
by hand with `tempo` in `mine.toml`.

## Site database

Published clips will live in Cloudflare D1. For now there is only a local copy,
kept in `site/.cloudflare/state`. It needs no Cloudflare account.

```
cd site
bun install
bun run db:migrate
bun run db:query "SELECT * FROM clips"
```

Schema changes go in a new numbered file in `site/migrations`. Unpublished clips
stay in `.mine/mine.db`.

## Tests

```
uv run pytest -q
```
