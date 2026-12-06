-- Historical sportsbook moneylines, one row per (fight, source).
--
-- This is the market baseline every model backtest is graded against. It is
-- deliberately separate from any live price archive: these rows come from
-- third-party compilations whose book and timestamp are not documented, so
-- they carry their provenance with them and are never mixed with prices we
-- observed ourselves.
--
-- Raw prices are stored, never only probabilities, so the de-vig method can
-- be changed later (see agentpredict.odds; the power method is the default).
-- `odds_a` / `odds_b` are American moneylines for fights.fighter_a_id /
-- fighter_b_id — the loader re-orients the source's red/blue order to ours.

CREATE TABLE historical_moneylines (
    fight_id      INTEGER NOT NULL REFERENCES fights (fight_id),
    source        TEXT NOT NULL,   -- e.g. 'kaggle:mdabbert/ultimate-ufc-dataset'
    price_kind    TEXT NOT NULL CHECK (price_kind IN ('open', 'close', 'unknown')),
    odds_a        REAL NOT NULL CHECK (odds_a <= -100 OR odds_a >= 100),
    odds_b        REAL NOT NULL CHECK (odds_b <= -100 OR odds_b >= 100),
    source_date   TEXT NOT NULL,   -- the fight date as the source gives it
    source_name_a TEXT NOT NULL,   -- the source's spelling of our fighter A
    source_name_b TEXT NOT NULL,
    match_rule    TEXT NOT NULL,   -- how the row was joined: 'exact', 'fuzzy', 'one-name'
    licence       TEXT,
    loaded_at     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    PRIMARY KEY (fight_id, source)
) WITHOUT ROWID;
