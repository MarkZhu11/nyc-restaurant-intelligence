-- Successful loads only. A row is inserted in the same transaction as the
-- three business tables, so its presence is the committed-load marker.

CREATE TABLE IF NOT EXISTS loaded_snapshots (
    snapshot_id VARCHAR PRIMARY KEY,
    source_sha256 VARCHAR NOT NULL,
    transform_version INTEGER NOT NULL,
    transform_fingerprint VARCHAR NOT NULL UNIQUE,
    transform_manifest_sha256 VARCHAR NOT NULL,
    restaurants_rows BIGINT NOT NULL,
    inspections_rows BIGINT NOT NULL,
    violations_rows BIGINT NOT NULL,
    loaded_at_utc TIMESTAMP NOT NULL
        DEFAULT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC'),
    CHECK (LENGTH(source_sha256) = 64),
    CHECK (LENGTH(transform_fingerprint) = 64),
    CHECK (LENGTH(transform_manifest_sha256) = 64),
    CHECK (restaurants_rows >= 0),
    CHECK (inspections_rows >= 0),
    CHECK (violations_rows >= 0)
);
