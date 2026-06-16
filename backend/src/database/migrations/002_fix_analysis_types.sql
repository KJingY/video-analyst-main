-- Migration 002: relax analysis_type CHECK constraint to include 'vision'
-- The initial schema only allowed granular types; the pipeline stores a
-- combined 'vision' record so we broaden the constraint here.
--
-- SQLite cannot ALTER a CHECK constraint in-place, so we recreate the table.

PRAGMA foreign_keys=OFF;

CREATE TABLE analysis_results_new (
    id              TEXT    PRIMARY KEY,
    video_id        TEXT    NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
    analysis_type   TEXT    NOT NULL
                            CHECK (analysis_type IN
                                   ('transcription','vision',
                                    'object_detection','scene_caption',
                                    'ocr','graph_detection')),
    result_json     TEXT    NOT NULL,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now')),
    UNIQUE (video_id, analysis_type)
);

INSERT INTO analysis_results_new SELECT * FROM analysis_results;

DROP TABLE analysis_results;

ALTER TABLE analysis_results_new RENAME TO analysis_results;

CREATE INDEX IF NOT EXISTS idx_analysis_video ON analysis_results (video_id);

PRAGMA foreign_keys=ON;
