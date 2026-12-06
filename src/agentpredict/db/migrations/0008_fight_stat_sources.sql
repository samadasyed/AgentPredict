-- Which source supplied a bout's round statistics, and from which document.
-- Round statistics come from more than one supplier (a bulk bootstrap file,
-- then a mirror read card by card), and D-014 requires that any supplier's
-- rows can be found and removed. One row per bout: the statistics of a bout
-- are always replaced as a whole.
CREATE TABLE fight_stat_sources (
    fight_id      INTEGER PRIMARY KEY REFERENCES fights (fight_id),
    source        TEXT NOT NULL,
    source_doc_id INTEGER REFERENCES raw_documents (doc_id),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX fight_stat_sources_source ON fight_stat_sources (source);

-- Everything held before this table existed came from the bootstrap file.
INSERT INTO fight_stat_sources (fight_id, source)
SELECT DISTINCT fight_id, 'ufcstats' FROM fight_round_stats;
