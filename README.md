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

## Tests

```
uv run pytest -q
```
