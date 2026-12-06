-- Retrospective walk-forward forecasts: what each model *would have said*.
--
-- For every historical bout and every headline model, the out-of-sample
-- probability from the chronological backtest — the model was fitted only on
-- bouts dated on or before `trained_through`, which is always earlier than
-- the bout. The de-vigged market price, where we hold one, is stored beside
-- them as model = 'market/close' (trained_through NULL).
--
-- These are backtests, computed after the fact with today's code. They are
-- kept apart from the `forecasts` ledger on purpose: the ledger holds only
-- probabilities that were frozen and published before the bout. This table
-- is derived data and is rebuilt wholesale by `ap backtest`.
--
-- `prob_a` is P(fighter A wins | the bout has a winner).

CREATE TABLE backtest_forecasts (
    fight_id        INTEGER NOT NULL REFERENCES fights (fight_id),
    model           TEXT NOT NULL,
    prob_a          REAL NOT NULL CHECK (prob_a > 0 AND prob_a < 1),
    trained_through TEXT,
    PRIMARY KEY (fight_id, model)
) WITHOUT ROWID;
