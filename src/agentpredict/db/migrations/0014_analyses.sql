-- Written notes about a bout: a preview, or an account of a market price move.
--
-- The text is prose around numbers that code assembled (the basis); it never
-- carries a probability of its own. A note is kept with everything needed to
-- say how it came to be: the facts it was given, whether a language model or
-- the fixed template wrote it, which model, prompt and seed, and what the
-- automatic check found. Rows are never updated: a rewritten note is a new
-- row, and the site shows the latest of each kind per bout.
CREATE TABLE analyses (
    analysis_id    INTEGER PRIMARY KEY,
    fight_id       INTEGER NOT NULL REFERENCES fights (fight_id),
    kind           TEXT NOT NULL CHECK (kind IN ('preview', 'move')),
    created_at     TEXT NOT NULL,             -- UTC ISO-8601
    basis_json     TEXT NOT NULL,             -- canonical JSON, see agentpredict.analysis.basis
    text           TEXT NOT NULL,
    source         TEXT NOT NULL CHECK (source IN ('model', 'template')),
    model_tag      TEXT,                      -- the language model that wrote it; NULL for a template
    prompt_version TEXT NOT NULL,
    seed           INTEGER,                   -- NULL for a template
    check_json     TEXT NOT NULL,             -- what the automatic check found, every attempt included
    CHECK ((source = 'model') = (model_tag IS NOT NULL AND seed IS NOT NULL))
);

CREATE INDEX analyses_by_bout ON analyses (fight_id, kind, analysis_id);

CREATE TRIGGER analyses_no_update BEFORE UPDATE ON analyses
BEGIN SELECT RAISE(ABORT, 'analyses are append-only: store a new note'); END;

CREATE TRIGGER analyses_no_delete BEFORE DELETE ON analyses
BEGIN SELECT RAISE(ABORT, 'analyses are append-only: store a new note'); END;
