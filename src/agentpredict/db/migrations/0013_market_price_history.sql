-- Price history of a market, as the venue publishes it: one row per point of
-- its own series (irregular timestamps, about every ten minutes at the
-- resolution we ask for). market_snapshots stays the record of what our own
-- requests saw (bid, ask, volume); this table is the line between them and
-- reaches back before we first looked.

CREATE TABLE market_price_history (
    market_id INTEGER NOT NULL REFERENCES markets (market_id),
    t         INTEGER NOT NULL,                                 -- epoch seconds, as the venue gives it
    price0    REAL NOT NULL CHECK (price0 BETWEEN 0 AND 1),     -- price of outcome0
    doc_id    INTEGER REFERENCES raw_documents (doc_id),
    PRIMARY KEY (market_id, t)
) WITHOUT ROWID;
