-- Stored report cards: one card's ledger forecasts scored against its results.
--
-- A card is a deterministic function of the ledger and the results, kept so
-- that what was published stays on record. Rows are never updated: when a
-- result changes after grading (a win overturned weeks later), the card is
-- rebuilt and stored as the next revision, and the earlier one stays.
CREATE TABLE report_cards (
    event_id    INTEGER NOT NULL REFERENCES events (event_id),
    revision    INTEGER NOT NULL CHECK (revision >= 1),
    created_at  TEXT NOT NULL,             -- UTC ISO-8601
    body_json   TEXT NOT NULL,             -- canonical JSON, see agentpredict.grading
    body_sha256 TEXT NOT NULL,
    PRIMARY KEY (event_id, revision)
) WITHOUT ROWID;

CREATE TRIGGER report_cards_no_update BEFORE UPDATE ON report_cards
BEGIN SELECT RAISE(ABORT, 'report cards are append-only: store a new revision'); END;

CREATE TRIGGER report_cards_no_delete BEFORE DELETE ON report_cards
BEGIN SELECT RAISE(ABORT, 'report cards are append-only: store a new revision'); END;
