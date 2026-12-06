-- Normalised name for identity matching and search (see ingest.identity.name_key):
-- ASCII-folded, lower-case, generational suffix dropped. Maintained by the
-- loader; rows that predate this column are backfilled on first use.
ALTER TABLE fighters ADD COLUMN name_key TEXT;

CREATE INDEX fighters_name_key ON fighters (name_key);
