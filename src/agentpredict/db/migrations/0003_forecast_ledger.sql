-- The forecast ledger: every probability the site publishes, frozen at issue.
--
-- This table is the product's credibility. It is append-only (enforced by
-- triggers) and hash-chained: each entry's hash covers its content and the
-- previous entry's hash, so no past forecast can be altered, removed, or
-- inserted without changing every later hash. The chain head is published
-- externally (see agentpredict.ledger), which lets anyone verify that the
-- record shown today is the record that existed before each fight.
--
-- `forecaster` identifies who made the forecast and is graded as its own row
-- on the scoreboard, e.g. 'model/elo-v1', 'market/polymarket',
-- 'baseline/coin-flip'. `prob_a` is P(fighter A wins | the bout has a winner).

CREATE TABLE forecasts (
    forecast_id  INTEGER PRIMARY KEY,
    fight_id     INTEGER NOT NULL REFERENCES fights (fight_id),
    forecaster   TEXT NOT NULL,
    issued_at    TEXT NOT NULL,            -- UTC ISO-8601, second precision
    prob_a       REAL NOT NULL CHECK (prob_a > 0 AND prob_a < 1),
    detail_json  TEXT NOT NULL DEFAULT '{}',  -- canonical JSON: inputs, version, market volume…
    prev_hash    TEXT NOT NULL,
    entry_hash   TEXT NOT NULL UNIQUE
);

CREATE INDEX forecasts_fight ON forecasts (fight_id, forecaster, issued_at);

CREATE TRIGGER forecasts_no_update BEFORE UPDATE ON forecasts
BEGIN
    SELECT RAISE(ABORT, 'the forecast ledger is append-only');
END;

CREATE TRIGGER forecasts_no_delete BEFORE DELETE ON forecasts
BEGIN
    SELECT RAISE(ABORT, 'the forecast ledger is append-only');
END;

-- Published checkpoints of the chain head (what was anchored externally, when).
CREATE TABLE ledger_checkpoints (
    checkpoint_id INTEGER PRIMARY KEY,
    created_at    TEXT NOT NULL,
    forecast_id   INTEGER NOT NULL REFERENCES forecasts (forecast_id),
    entry_hash    TEXT NOT NULL,
    anchor        TEXT NOT NULL,           -- e.g. 'git', 'opentimestamps'
    anchor_ref    TEXT                     -- commit SHA, proof file path, …
);
