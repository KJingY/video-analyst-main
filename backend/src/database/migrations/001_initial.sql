-- Migration 001: initial schema
-- All tables for the Video Analyst application.

-- ── videos ───────────────────────────────────────────────────────────────────
-- Stores metadata for every uploaded video file.
-- analysis_status tracks where the background pipeline is.
CREATE TABLE IF NOT EXISTS videos (
    id                  TEXT    PRIMARY KEY,
    filename            TEXT    NOT NULL,
    absolute_path       TEXT    NOT NULL UNIQUE,
    file_size_bytes     INTEGER NOT NULL,
    duration_seconds    REAL,
    width               INTEGER,
    height              INTEGER,
    fps                 REAL,
    codec               TEXT,
    mime_type           TEXT    NOT NULL DEFAULT 'video/mp4',
    analysis_status     TEXT    NOT NULL DEFAULT 'pending'
                                CHECK (analysis_status IN
                                       ('pending','in_progress','completed','failed','cached')),
    uploaded_at         TEXT    NOT NULL DEFAULT (datetime('now')),
    analyzed_at         TEXT
);

CREATE INDEX IF NOT EXISTS idx_videos_status     ON videos (analysis_status);
CREATE INDEX IF NOT EXISTS idx_videos_uploaded   ON videos (uploaded_at DESC);

-- ── sessions ─────────────────────────────────────────────────────────────────
-- A chat session optionally linked to a video.
CREATE TABLE IF NOT EXISTS sessions (
    id              TEXT    PRIMARY KEY,
    title           TEXT    NOT NULL DEFAULT 'Untitled Session',
    video_id        TEXT    REFERENCES videos(id) ON DELETE SET NULL,
    message_count   INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_sessions_video    ON sessions (video_id);
CREATE INDEX IF NOT EXISTS idx_sessions_updated  ON sessions (updated_at DESC);

-- ── messages ─────────────────────────────────────────────────────────────────
-- Individual chat turns within a session.
CREATE TABLE IF NOT EXISTS messages (
    id                  TEXT    PRIMARY KEY,
    session_id          TEXT    NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role                TEXT    NOT NULL CHECK (role IN ('user','assistant','system')),
    content             TEXT    NOT NULL,
    agent_used          TEXT,               -- e.g. "TRANSCRIPTION"
    tools_called_json   TEXT    NOT NULL DEFAULT '[]',
    confidence          REAL,
    was_clarification   INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_messages_session  ON messages (session_id, created_at);

-- ── analysis_results ─────────────────────────────────────────────────────────
-- Cached analysis output keyed by (video_id, analysis_type).
-- One row per analysis type per video; UPSERT to replace stale cache.
CREATE TABLE IF NOT EXISTS analysis_results (
    id              TEXT    PRIMARY KEY,
    video_id        TEXT    NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    analysis_type   TEXT    NOT NULL
                            CHECK (analysis_type IN
                                   ('transcription','object_detection',
                                    'scene_caption','ocr','graph_detection')),
    result_json     TEXT    NOT NULL,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (video_id, analysis_type)
);

CREATE INDEX IF NOT EXISTS idx_analysis_video ON analysis_results (video_id);

-- ── generated_files ───────────────────────────────────────────────────────────
-- Tracks every PDF / PPTX produced by the Report Agent.
CREATE TABLE IF NOT EXISTS generated_files (
    id                  TEXT    PRIMARY KEY,
    session_id          TEXT    REFERENCES sessions(id)  ON DELETE SET NULL,
    video_id            TEXT    REFERENCES videos(id)    ON DELETE SET NULL,
    file_type           TEXT    NOT NULL CHECK (file_type IN ('pdf','pptx')),
    filename            TEXT    NOT NULL,
    absolute_path       TEXT    NOT NULL,
    file_size_bytes     INTEGER NOT NULL DEFAULT 0,
    title               TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_files_session ON generated_files (session_id);
CREATE INDEX IF NOT EXISTS idx_files_video   ON generated_files (video_id);

-- ── message_files (junction) ─────────────────────────────────────────────────
-- Links which generated files were produced during a specific message.
CREATE TABLE IF NOT EXISTS message_files (
    message_id  TEXT NOT NULL REFERENCES messages(id)        ON DELETE CASCADE,
    file_id     TEXT NOT NULL REFERENCES generated_files(id) ON DELETE CASCADE,
    PRIMARY KEY (message_id, file_id)
);
