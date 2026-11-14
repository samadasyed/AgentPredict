-- Prediction-market and sportsbook prices for bouts.
--
-- `markets` is one two-outcome "who wins" market at one venue. The venue's own
-- outcome order (outcome 0 / outcome 1) is kept as-is; `outcome0_is_a` says how
-- it maps onto the bout's stored fighter A / fighter B once the market has been
-- matched to a bout. An unmatched market (fight_id NULL) is kept and retried:
-- it is either a bout we have not ingested yet or not a UFC bout at all.
CREATE TABLE markets (
    market_id       INTEGER PRIMARY KEY,
    venue           TEXT NOT NULL,           -- 'polymarket'
    venue_market_id TEXT NOT NULL,           -- Polymarket: conditionId
    venue_slug      TEXT,                    -- venue's event slug, for linking back
    title           TEXT NOT NULL,
    outcome0        TEXT NOT NULL,           -- labels exactly as the venue prints them
    outcome1        TEXT NOT NULL,
    token0          TEXT,                    -- venue instrument ids (price-history key)
    token1          TEXT,
    starts_at       TEXT,                    -- venue's stated start; often hours early
    fight_id        INTEGER REFERENCES fights (fight_id),
    outcome0_is_a   INTEGER CHECK (outcome0_is_a IN (0, 1)),
    matched_by      TEXT,
    first_seen_at   TEXT NOT NULL,
    last_seen_at    TEXT NOT NULL,           -- last time the venue listed it as open
    closed_at       TEXT,
    resolution      TEXT CHECK (resolution IN ('outcome0', 'outcome1', 'split')),
    UNIQUE (venue, venue_market_id),
    CHECK ((fight_id IS NULL) = (outcome0_is_a IS NULL))
);

CREATE INDEX markets_fight ON markets (fight_id);

-- What the order book looked like each time we looked. Prices are for
-- outcome 0, in probability units (0..1). Append-only by convention.
CREATE TABLE market_snapshots (
    market_id   INTEGER NOT NULL REFERENCES markets (market_id),
    observed_at TEXT NOT NULL,               -- when our request was answered (UTC)
    best_bid    REAL,
    best_ask    REAL,
    last_trade  REAL,
    volume      REAL,                        -- cumulative traded, USD
    liquidity   REAL,                        -- resting order value, USD
    doc_id      INTEGER REFERENCES raw_documents (doc_id),
    PRIMARY KEY (market_id, observed_at)
) WITHOUT ROWID;
