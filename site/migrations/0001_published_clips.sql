-- Published clips only. IDs are the ones mine.db uses.
CREATE TABLE clips (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    section TEXT NOT NULL,
    duration REAL NOT NULL,              -- seconds
    bpm REAL,
    bpm_source TEXT,                     -- 'estimated' or 'set'
    key TEXT,                            -- none for percussion
    key_source TEXT,
    weight REAL NOT NULL DEFAULT 1,      -- 2 for a strong upvote
    audio_key TEXT NOT NULL,             -- R2 object, AAC preview
    wav_key TEXT NOT NULL                -- R2 object, original WAV
);
CREATE INDEX clips_section ON clips (section);

CREATE TABLE packs (
    id TEXT PRIMARY KEY,
    section TEXT NOT NULL,
    zip_key TEXT NOT NULL,               -- R2 object
    size INTEGER NOT NULL                -- bytes
);
