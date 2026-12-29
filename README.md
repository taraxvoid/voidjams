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

Tempo is estimated from the percussion track and can drift from the truth. Set it
by hand with `tempo` in `mine.toml`.

## Tests

```
uv run pytest -q
```
