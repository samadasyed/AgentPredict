-- Bronze layer index: one row per fetch of a source document.
--
-- The document bytes live in the content-addressed raw store on disk
-- (see agentpredict.rawstore); this table records what was fetched, when, and
-- which blob holds it. Rows are append-only: re-fetching a URL adds a row, and
-- unchanged content simply points at the same blob. That gives us historical
-- snapshots and lets every normalized record cite the exact document it was
-- parsed from.
CREATE TABLE raw_documents (
    doc_id         INTEGER PRIMARY KEY,
    source         TEXT NOT NULL,              -- e.g. 'ufcstats', 'polymarket'
    kind           TEXT NOT NULL,              -- e.g. 'event', 'fight', 'fighter'
    url            TEXT NOT NULL,
    fetched_at     TEXT NOT NULL,              -- UTC ISO-8601
    http_status    INTEGER NOT NULL,
    content_sha256 TEXT NOT NULL,
    size_bytes     INTEGER NOT NULL,
    etag           TEXT,
    last_modified  TEXT
);

CREATE INDEX raw_documents_url ON raw_documents (url, fetched_at DESC);
CREATE INDEX raw_documents_source_kind ON raw_documents (source, kind, fetched_at DESC);
