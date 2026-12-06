-- Normalized layer: fighters, events, fights, and per-round statistics.
--
-- Design notes
-- * Our own integer keys are canonical; every external identifier lives in an
--   *_xref table so several sources can point at one entity and identity
--   resolution is an explicit, auditable mapping rather than a name match.
-- * `slug` is the stable public URL key.
-- * Dates are ISO-8601 TEXT (YYYY-MM-DD); durations are integer seconds;
--   lengths are stored in the unit the source reports (inches) to avoid
--   lossy round-trips — convert at the presentation edge.
-- * `source_doc_id` cites the raw document a row was last derived from
--   (NULL only for rows loaded from a bulk bootstrap file).

CREATE TABLE fighters (
    fighter_id    INTEGER PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    nickname      TEXT,
    date_of_birth TEXT,
    height_in     REAL,
    reach_in      REAL,
    weight_lb     REAL,              -- listed weight, not a fight-night weight
    stance        TEXT CHECK (stance IN ('Orthodox', 'Southpaw', 'Switch', 'Open Stance', 'Sideways')),
    source_doc_id INTEGER REFERENCES raw_documents (doc_id),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX fighters_name ON fighters (name COLLATE NOCASE);

CREATE TABLE fighter_xref (
    source     TEXT NOT NULL,
    source_key TEXT NOT NULL,
    fighter_id INTEGER NOT NULL REFERENCES fighters (fighter_id),
    PRIMARY KEY (source, source_key)
);

CREATE INDEX fighter_xref_fighter ON fighter_xref (fighter_id);

CREATE TABLE events (
    event_id      INTEGER PRIMARY KEY,
    slug          TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    event_date    TEXT NOT NULL,
    location      TEXT,
    promotion     TEXT NOT NULL DEFAULT 'UFC',
    status        TEXT NOT NULL CHECK (status IN ('scheduled', 'completed', 'cancelled')),
    source_doc_id INTEGER REFERENCES raw_documents (doc_id),
    updated_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);

CREATE INDEX events_date ON events (event_date);

CREATE TABLE event_xref (
    source     TEXT NOT NULL,
    source_key TEXT NOT NULL,
    event_id   INTEGER NOT NULL REFERENCES events (event_id),
    PRIMARY KEY (source, source_key)
);

-- One row per bout. Fighter A / B is the source's listing order for the bout
-- (red / blue corner where known). The order carries no outcome information
-- by construction, but corner assignment correlates with being the favourite,
-- so models must be symmetric in A and B — see docs/EXPERIMENTS.md.
CREATE TABLE fights (
    fight_id         INTEGER PRIMARY KEY,
    event_id         INTEGER NOT NULL REFERENCES events (event_id),
    card_position    INTEGER,          -- 1 = main event, counting down the card
    fighter_a_id     INTEGER NOT NULL REFERENCES fighters (fighter_id),
    fighter_b_id     INTEGER NOT NULL REFERENCES fighters (fighter_id),
    weight_class     TEXT,             -- normalized division, e.g. 'Lightweight'
    gender           TEXT CHECK (gender IN ('M', 'F')),
    is_title_fight   INTEGER NOT NULL DEFAULT 0 CHECK (is_title_fight IN (0, 1)),
    is_interim_title INTEGER NOT NULL DEFAULT 0 CHECK (is_interim_title IN (0, 1)),
    bout_label       TEXT,             -- the source's raw description of the bout
    scheduled_rounds INTEGER,
    time_format      TEXT,             -- raw, e.g. '3 Rnd (5-5-5)'
    status           TEXT NOT NULL CHECK (status IN ('scheduled', 'completed', 'cancelled')),
    outcome          TEXT CHECK (outcome IN ('a', 'b', 'draw', 'nc')),
    method           TEXT CHECK (method IN ('KO/TKO', 'SUB', 'U-DEC', 'S-DEC', 'M-DEC',
                                            'DOC', 'DQ', 'OVERTURNED', 'CNC', 'OTHER')),
    method_detail    TEXT,
    end_round        INTEGER,
    end_time_s       INTEGER,          -- seconds elapsed in the final round
    duration_s       INTEGER,          -- total fight time in seconds
    referee          TEXT,
    source_doc_id    INTEGER REFERENCES raw_documents (doc_id),
    updated_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK (fighter_a_id <> fighter_b_id),
    CHECK ((status = 'completed') = (outcome IS NOT NULL))
);

CREATE INDEX fights_event ON fights (event_id);
CREATE INDEX fights_fighter_a ON fights (fighter_a_id);
CREATE INDEX fights_fighter_b ON fights (fighter_b_id);

CREATE TABLE fight_xref (
    source     TEXT NOT NULL,
    source_key TEXT NOT NULL,
    fight_id   INTEGER NOT NULL REFERENCES fights (fight_id),
    PRIMARY KEY (source, source_key)
);

-- Per-fighter, per-round counting statistics. Fight totals are not stored:
-- they are the sum over rounds (see the fight_totals view), which removes a
-- whole class of total-vs-rounds inconsistencies.
CREATE TABLE fight_round_stats (
    fight_id        INTEGER NOT NULL REFERENCES fights (fight_id),
    fighter_id      INTEGER NOT NULL REFERENCES fighters (fighter_id),
    round           INTEGER NOT NULL CHECK (round >= 1),
    knockdowns      INTEGER NOT NULL,
    sig_landed      INTEGER NOT NULL,
    sig_attempted   INTEGER NOT NULL,
    total_landed    INTEGER NOT NULL,
    total_attempted INTEGER NOT NULL,
    td_landed       INTEGER NOT NULL,
    td_attempted    INTEGER NOT NULL,
    sub_attempts    INTEGER NOT NULL,
    reversals       INTEGER NOT NULL,
    control_s       INTEGER,          -- NULL where the source did not track control time
    head_landed     INTEGER NOT NULL,
    head_attempted  INTEGER NOT NULL,
    body_landed     INTEGER NOT NULL,
    body_attempted  INTEGER NOT NULL,
    leg_landed      INTEGER NOT NULL,
    leg_attempted   INTEGER NOT NULL,
    distance_landed    INTEGER NOT NULL,
    distance_attempted INTEGER NOT NULL,
    clinch_landed      INTEGER NOT NULL,
    clinch_attempted   INTEGER NOT NULL,
    ground_landed      INTEGER NOT NULL,
    ground_attempted   INTEGER NOT NULL,
    PRIMARY KEY (fight_id, fighter_id, round),
    CHECK (sig_landed <= sig_attempted),
    CHECK (total_landed <= total_attempted),
    CHECK (td_landed <= td_attempted)
) WITHOUT ROWID;

CREATE VIEW fight_totals AS
SELECT
    fight_id,
    fighter_id,
    COUNT(*)             AS rounds_recorded,
    SUM(knockdowns)      AS knockdowns,
    SUM(sig_landed)      AS sig_landed,
    SUM(sig_attempted)   AS sig_attempted,
    SUM(total_landed)    AS total_landed,
    SUM(total_attempted) AS total_attempted,
    SUM(td_landed)       AS td_landed,
    SUM(td_attempted)    AS td_attempted,
    SUM(sub_attempts)    AS sub_attempts,
    SUM(reversals)       AS reversals,
    SUM(control_s)       AS control_s,
    SUM(head_landed)     AS head_landed,
    SUM(head_attempted)  AS head_attempted,
    SUM(body_landed)     AS body_landed,
    SUM(body_attempted)  AS body_attempted,
    SUM(leg_landed)      AS leg_landed,
    SUM(leg_attempted)   AS leg_attempted,
    SUM(distance_landed)    AS distance_landed,
    SUM(distance_attempted) AS distance_attempted,
    SUM(clinch_landed)      AS clinch_landed,
    SUM(clinch_attempted)   AS clinch_attempted,
    SUM(ground_landed)      AS ground_landed,
    SUM(ground_attempted)   AS ground_attempted
FROM fight_round_stats
GROUP BY fight_id, fighter_id;
