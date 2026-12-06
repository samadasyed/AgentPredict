-- Cross-source verification queue.
--
-- When a second source describes an entity we already hold and disagrees on a
-- fact (who won, the method, the round, a date of birth), we keep the value
-- from the entity's first source and record the disagreement here instead of
-- silently overwriting or silently ignoring it. One row per (entity, field,
-- disagreeing source); re-ingesting the same disagreement updates the row.
CREATE TABLE data_discrepancies (
    discrepancy_id INTEGER PRIMARY KEY,
    entity         TEXT NOT NULL CHECK (entity IN ('fighter', 'event', 'fight')),
    entity_id      INTEGER NOT NULL,
    field          TEXT NOT NULL,
    held_value     TEXT,
    other_source   TEXT NOT NULL,
    other_value    TEXT,
    detected_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    resolved_at    TEXT,
    resolution     TEXT,
    UNIQUE (entity, entity_id, field, other_source)
);
