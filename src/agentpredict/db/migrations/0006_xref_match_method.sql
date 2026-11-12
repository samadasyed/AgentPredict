-- How a source identifier came to point at a fighter: 'created' (the source
-- introduced the fighter), 'exact' (normalised names equal), or one of the
-- looser tiers in ingest.identity ('reordered', 'subset', 'fuzzy'). Loose
-- matches are the ones worth auditing; NULL means the link predates this column.
ALTER TABLE fighter_xref ADD COLUMN matched_by TEXT;
