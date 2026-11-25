-- Derived rating tables, rebuilt wholesale by `ap rate`.
--
-- The display rating is the Glicko-style system in agentpredict.ratings.glicko
-- (settings in agentpredict.modeling.features.FeatureConfig): `rating` is on
-- the familiar Elo scale (1500 = a newcomer) and `rd` is its rating deviation,
-- roughly a standard error in rating points. Both `rd` columns are nullable
-- so a rating system without uncertainty could populate the same tables.

-- One row per fighter per completed bout: the rating going in and coming out.
CREATE TABLE fighter_rating_history (
    fight_id    INTEGER NOT NULL REFERENCES fights (fight_id),
    fighter_id  INTEGER NOT NULL REFERENCES fighters (fighter_id),
    rating_pre  REAL NOT NULL,
    rating_post REAL NOT NULL,
    rd_pre      REAL,
    rd_post     REAL,
    PRIMARY KEY (fight_id, fighter_id)
) WITHOUT ROWID;

CREATE INDEX fighter_rating_history_fighter ON fighter_rating_history (fighter_id);

-- One row per fighter with at least one completed bout.
--   rd           : deviation as of the day the table was built, i.e. already
--                  widened for the time since the last bout
--   bouts        : completed bouts in our database (draws and no-contests included)
--   weight_class : division of the fighter's most recent bout
--   is_active    : fought within the 24 months before the table was built
CREATE TABLE fighter_current_rating (
    fighter_id      INTEGER PRIMARY KEY REFERENCES fighters (fighter_id),
    rating          REAL NOT NULL,
    rd              REAL,
    bouts           INTEGER NOT NULL,
    last_fight_date TEXT NOT NULL,
    weight_class    TEXT,
    is_active       INTEGER NOT NULL CHECK (is_active IN (0, 1))
);

CREATE INDEX fighter_current_rating_rank
    ON fighter_current_rating (is_active, weight_class, rating DESC);
