-- Stage 07 model contract for DuckDB.
-- All business entities are snapshot-scoped so the same source snapshot can be
-- loaded idempotently without overwriting another data version.

CREATE TABLE IF NOT EXISTS restaurants (
    snapshot_id VARCHAR NOT NULL,
    camis VARCHAR NOT NULL,
    dba VARCHAR,
    boro VARCHAR,
    building VARCHAR,
    street VARCHAR,
    zipcode VARCHAR,
    phone VARCHAR,
    cuisine_description VARCHAR,
    latitude DOUBLE,
    longitude DOUBLE,
    community_board INTEGER,
    council_district INTEGER,
    census_tract VARCHAR,
    bin VARCHAR,
    bbl VARCHAR,
    nta VARCHAR,
    location_wkt VARCHAR,
    record_date DATE,
    not_yet_inspected BOOLEAN NOT NULL DEFAULT FALSE,
    has_data_quality_warning BOOLEAN NOT NULL DEFAULT FALSE,
    source_row_count BIGINT NOT NULL,
    PRIMARY KEY (snapshot_id, camis),
    CHECK (LENGTH(TRIM(snapshot_id)) > 0),
    CHECK (LENGTH(TRIM(camis)) > 0),
    CHECK (source_row_count >= 1)
);

CREATE TABLE IF NOT EXISTS inspections (
    snapshot_id VARCHAR NOT NULL,
    inspection_id VARCHAR NOT NULL,
    camis VARCHAR NOT NULL,
    inspection_date DATE NOT NULL,
    inspection_type VARCHAR NOT NULL,
    action VARCHAR,
    score INTEGER,
    grade VARCHAR,
    grade_date DATE,
    record_date DATE,
    inspection_status VARCHAR NOT NULL,
    has_violations BOOLEAN NOT NULL,
    missing_violation_code BOOLEAN NOT NULL DEFAULT FALSE,
    has_data_quality_warning BOOLEAN NOT NULL DEFAULT FALSE,
    source_row_count BIGINT NOT NULL,
    PRIMARY KEY (snapshot_id, inspection_id),
    UNIQUE (snapshot_id, camis, inspection_date, inspection_type),
    FOREIGN KEY (snapshot_id, camis)
        REFERENCES restaurants (snapshot_id, camis),
    CHECK (LENGTH(TRIM(snapshot_id)) > 0),
    CHECK (LENGTH(TRIM(inspection_id)) > 0),
    CHECK (LENGTH(TRIM(camis)) > 0),
    CHECK (LENGTH(TRIM(inspection_type)) > 0),
    CHECK (inspection_date <> DATE '1900-01-01'),
    CHECK (
        inspection_status IN (
            'violations_cited',
            'no_violations',
            'reopened',
            'closed',
            'reclosed',
            'cited_missing_code',
            'unknown'
        )
    ),
    CHECK (NOT (has_violations AND missing_violation_code)),
    CHECK (source_row_count >= 1)
);

CREATE TABLE IF NOT EXISTS violations (
    snapshot_id VARCHAR NOT NULL,
    violation_id VARCHAR NOT NULL,
    inspection_id VARCHAR NOT NULL,
    violation_code VARCHAR NOT NULL,
    violation_description VARCHAR,
    critical_flag VARCHAR,
    source_row_hash VARCHAR NOT NULL,
    source_row_count BIGINT NOT NULL,
    is_exact_duplicate_group BOOLEAN NOT NULL DEFAULT FALSE,
    has_data_quality_warning BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (snapshot_id, violation_id),
    UNIQUE (snapshot_id, inspection_id, violation_code),
    FOREIGN KEY (snapshot_id, inspection_id)
        REFERENCES inspections (snapshot_id, inspection_id),
    CHECK (LENGTH(TRIM(snapshot_id)) > 0),
    CHECK (LENGTH(TRIM(violation_id)) > 0),
    CHECK (LENGTH(TRIM(inspection_id)) > 0),
    CHECK (LENGTH(TRIM(violation_code)) > 0),
    CHECK (LENGTH(source_row_hash) = 64),
    CHECK (source_row_count >= 1),
    CHECK (is_exact_duplicate_group = (source_row_count > 1))
);
