-- Stage 10 independent validation checks.
--
-- The Python runner creates two TEMP tables before executing these statements:
--   validation_context(snapshot_id, source_sha256, raw_metadata_row_count)
--   validation_raw (normalized Raw rows with source-row lineage)
--
-- Every named statement must return exactly one non-negative failure_count.

-- check: metadata.committed_load_marker
-- description: The selected Snapshot has exactly one committed load marker.
SELECT CASE WHEN COUNT(*) = 1 THEN 0 ELSE 1 END AS failure_count
FROM loaded_snapshots l
JOIN validation_context c USING (snapshot_id);

-- check: metadata.source_hash_matches_raw
-- description: The committed source hash matches the independently validated Raw CSV.
SELECT COUNT(*) AS failure_count
FROM loaded_snapshots l
JOIN validation_context c USING (snapshot_id)
WHERE l.source_sha256 <> c.source_sha256;

-- check: metadata.marker_counts_match_tables
-- description: Load-marker entity counts equal counts read directly from the database.
SELECT COUNT(*) AS failure_count
FROM loaded_snapshots l
JOIN validation_context c USING (snapshot_id)
WHERE l.restaurants_rows <> (
        SELECT COUNT(*) FROM restaurants r WHERE r.snapshot_id = c.snapshot_id
    )
   OR l.inspections_rows <> (
        SELECT COUNT(*) FROM inspections i WHERE i.snapshot_id = c.snapshot_id
    )
   OR l.violations_rows <> (
        SELECT COUNT(*) FROM violations v WHERE v.snapshot_id = c.snapshot_id
    );

-- check: required.restaurant_fields
-- description: Restaurant keys, lineage count, and required flags are populated.
SELECT COUNT(*) AS failure_count
FROM restaurants r
JOIN validation_context c USING (snapshot_id)
WHERE NULLIF(TRIM(r.snapshot_id), '') IS NULL
   OR NULLIF(TRIM(r.camis), '') IS NULL
   OR r.not_yet_inspected IS NULL
   OR r.has_data_quality_warning IS NULL
   OR r.source_row_count IS NULL
   OR r.source_row_count < 1;

-- check: required.inspection_fields
-- description: Inspection keys, dates, type, status, flags, and lineage count are populated.
SELECT COUNT(*) AS failure_count
FROM inspections i
JOIN validation_context c USING (snapshot_id)
WHERE NULLIF(TRIM(i.snapshot_id), '') IS NULL
   OR NULLIF(TRIM(i.inspection_id), '') IS NULL
   OR NULLIF(TRIM(i.camis), '') IS NULL
   OR i.inspection_date IS NULL
   OR NULLIF(TRIM(i.inspection_type), '') IS NULL
   OR NULLIF(TRIM(i.inspection_status), '') IS NULL
   OR i.has_violations IS NULL
   OR i.missing_violation_code IS NULL
   OR i.has_data_quality_warning IS NULL
   OR i.source_row_count IS NULL
   OR i.source_row_count < 1;

-- check: required.violation_fields
-- description: Violation keys, code, hash, flags, and lineage count are populated.
SELECT COUNT(*) AS failure_count
FROM violations v
JOIN validation_context c USING (snapshot_id)
WHERE NULLIF(TRIM(v.snapshot_id), '') IS NULL
   OR NULLIF(TRIM(v.violation_id), '') IS NULL
   OR NULLIF(TRIM(v.inspection_id), '') IS NULL
   OR NULLIF(TRIM(v.violation_code), '') IS NULL
   OR NULLIF(TRIM(v.source_row_hash), '') IS NULL
   OR v.is_exact_duplicate_group IS NULL
   OR v.has_data_quality_warning IS NULL
   OR v.source_row_count IS NULL
   OR v.source_row_count < 1;

-- check: keys.identifier_formats
-- description: CAMIS and deterministic surrogate identifiers use their contracted formats.
SELECT COUNT(*) AS failure_count
FROM (
    SELECT r.camis AS value, '^[0-9]{8}$' AS pattern
    FROM restaurants r JOIN validation_context c USING (snapshot_id)
    UNION ALL
    SELECT i.inspection_id, '^insp_[0-9a-f]{32}$'
    FROM inspections i JOIN validation_context c USING (snapshot_id)
    UNION ALL
    SELECT v.violation_id, '^viol_[0-9a-f]{32}$'
    FROM violations v JOIN validation_context c USING (snapshot_id)
) identifiers
WHERE NOT REGEXP_FULL_MATCH(value, pattern);

-- check: keys.source_hash_format
-- description: Violation source hashes are lowercase 64-character SHA-256 values.
SELECT COUNT(*) AS failure_count
FROM violations v
JOIN validation_context c USING (snapshot_id)
WHERE NOT REGEXP_FULL_MATCH(v.source_row_hash, '^[0-9a-f]{64}$');

-- check: keys.uniqueness
-- description: Physical and candidate keys contain no duplicate groups.
SELECT COALESCE(SUM(groups), 0)::BIGINT AS failure_count
FROM (
    SELECT COUNT(*) AS groups FROM (
        SELECT r.snapshot_id, r.camis
        FROM restaurants r JOIN validation_context c USING (snapshot_id)
        GROUP BY r.snapshot_id, r.camis HAVING COUNT(*) > 1
    )
    UNION ALL
    SELECT COUNT(*) FROM (
        SELECT i.snapshot_id, i.inspection_id
        FROM inspections i JOIN validation_context c USING (snapshot_id)
        GROUP BY i.snapshot_id, i.inspection_id HAVING COUNT(*) > 1
    )
    UNION ALL
    SELECT COUNT(*) FROM (
        SELECT i.snapshot_id, i.camis, i.inspection_date, i.inspection_type
        FROM inspections i JOIN validation_context c USING (snapshot_id)
        GROUP BY i.snapshot_id, i.camis, i.inspection_date, i.inspection_type
        HAVING COUNT(*) > 1
    )
    UNION ALL
    SELECT COUNT(*) FROM (
        SELECT v.snapshot_id, v.violation_id
        FROM violations v JOIN validation_context c USING (snapshot_id)
        GROUP BY v.snapshot_id, v.violation_id HAVING COUNT(*) > 1
    )
    UNION ALL
    SELECT COUNT(*) FROM (
        SELECT v.snapshot_id, v.inspection_id, v.violation_code
        FROM violations v JOIN validation_context c USING (snapshot_id)
        GROUP BY v.snapshot_id, v.inspection_id, v.violation_code
        HAVING COUNT(*) > 1
    )
) duplicate_counts;

-- check: relationships.foreign_keys
-- description: Every Inspection has a Restaurant and every Violation has an Inspection.
SELECT COALESCE(SUM(failures), 0)::BIGINT AS failure_count
FROM (
    SELECT COUNT(*) AS failures
    FROM inspections i
    JOIN validation_context c USING (snapshot_id)
    ANTI JOIN restaurants r
      ON r.snapshot_id = i.snapshot_id AND r.camis = i.camis
    UNION ALL
    SELECT COUNT(*)
    FROM violations v
    JOIN validation_context c USING (snapshot_id)
    ANTI JOIN inspections i
      ON i.snapshot_id = v.snapshot_id AND i.inspection_id = v.inspection_id
) orphan_counts;

-- check: enums.restaurant_boro
-- description: Borough values are one of the five named boroughs or the documented 0 sentinel.
SELECT COUNT(*) AS failure_count
FROM restaurants r
JOIN validation_context c USING (snapshot_id)
WHERE r.boro IS NOT NULL
  AND r.boro NOT IN ('Manhattan', 'Bronx', 'Brooklyn', 'Queens', 'Staten Island', '0');

-- check: enums.inspection_action
-- description: Every real Inspection has one of the five documented Action values.
SELECT COUNT(*) AS failure_count
FROM inspections i
JOIN validation_context c USING (snapshot_id)
WHERE i.action IS NULL OR i.action NOT IN (
    'Violations were cited in the following area(s).',
    'No violations were recorded at the time of this inspection.',
    'Establishment re-opened by DOHMH.',
    'Establishment re-closed by DOHMH.',
    'Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed.'
);

-- check: enums.grade
-- description: Non-null Grades remain inside the documented source domain.
SELECT COUNT(*) AS failure_count
FROM inspections i
JOIN validation_context c USING (snapshot_id)
WHERE i.grade IS NOT NULL AND i.grade NOT IN ('N', 'A', 'B', 'C', 'Z', 'P');

-- check: enums.inspection_status
-- description: Derived Inspection statuses remain inside the controlled clean domain.
SELECT COUNT(*) AS failure_count
FROM inspections i
JOIN validation_context c USING (snapshot_id)
WHERE i.inspection_status NOT IN (
    'violations_cited', 'no_violations', 'reopened', 'closed', 'reclosed',
    'cited_missing_code', 'unknown'
);

-- check: enums.critical_flag
-- description: Canonical Violations have a documented criticality value.
SELECT COUNT(*) AS failure_count
FROM violations v
JOIN validation_context c USING (snapshot_id)
WHERE v.critical_flag IS NULL
   OR v.critical_flag NOT IN ('Critical', 'Not Critical', 'Not Applicable');

-- check: dates.inspection_and_record_order
-- description: Real Inspection dates exclude the placeholder and do not follow Record Date.
SELECT COUNT(*) AS failure_count
FROM inspections i
JOIN validation_context c USING (snapshot_id)
WHERE i.inspection_date = DATE '1900-01-01'
   OR i.record_date IS NULL
   OR i.inspection_date > i.record_date;

-- check: dates.grade_order
-- description: Grade Date, when present, falls between Inspection Date and Record Date.
SELECT COUNT(*) AS failure_count
FROM inspections i
JOIN validation_context c USING (snapshot_id)
WHERE i.grade_date IS NOT NULL
  AND (i.grade_date < i.inspection_date OR i.grade_date > i.record_date);

-- check: dates.restaurant_record_date
-- description: Restaurant Record Date is populated and not later than the Raw extract record date.
SELECT COUNT(*) AS failure_count
FROM restaurants r
JOIN validation_context c USING (snapshot_id)
WHERE r.record_date IS NULL
   OR r.record_date > (
       SELECT MAX(vr.record_date) FROM validation_raw vr
   );

-- check: semantics.restaurant_not_yet_inspected
-- description: not_yet_inspected exactly represents the absence of real Inspections.
SELECT COUNT(*) AS failure_count
FROM restaurants r
JOIN validation_context c USING (snapshot_id)
WHERE r.not_yet_inspected IS DISTINCT FROM NOT EXISTS (
    SELECT 1 FROM inspections i
    WHERE i.snapshot_id = r.snapshot_id AND i.camis = r.camis
);

-- check: semantics.inspection_violation_flags
-- description: has_violations and missing_violation_code agree with child rows and Action.
SELECT COUNT(*) AS failure_count
FROM inspections i
JOIN validation_context c USING (snapshot_id)
WHERE i.has_violations IS DISTINCT FROM EXISTS (
        SELECT 1 FROM violations v
        WHERE v.snapshot_id = i.snapshot_id AND v.inspection_id = i.inspection_id
    )
   OR i.missing_violation_code IS DISTINCT FROM (
        NOT i.has_violations AND i.action IN (
            'Violations were cited in the following area(s).',
            'Establishment re-closed by DOHMH.',
            'Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed.'
        )
    );

-- check: semantics.inspection_status_derivation
-- description: Inspection status is reproducible from Action and coded-Violation presence.
SELECT COUNT(*) AS failure_count
FROM inspections i
JOIN validation_context c USING (snapshot_id)
WHERE i.inspection_status IS DISTINCT FROM CASE
    WHEN i.action = 'No violations were recorded at the time of this inspection.'
         AND NOT i.has_violations THEN 'no_violations'
    WHEN i.action = 'Establishment re-opened by DOHMH.' THEN 'reopened'
    WHEN i.action = 'Establishment re-closed by DOHMH.' THEN 'reclosed'
    WHEN i.action = 'Establishment Closed by DOHMH. Violations were cited in the following area(s) and those requiring immediate action were addressed.' THEN 'closed'
    WHEN i.action = 'Violations were cited in the following area(s).'
         AND i.has_violations THEN 'violations_cited'
    WHEN i.action = 'Violations were cited in the following area(s).'
         AND NOT i.has_violations THEN 'cited_missing_code'
    ELSE 'unknown'
END;

-- check: semantics.exact_duplicate_flag
-- description: Exact-duplicate flag exactly represents a lineage count greater than one.
SELECT COUNT(*) AS failure_count
FROM violations v
JOIN validation_context c USING (snapshot_id)
WHERE v.is_exact_duplicate_group IS DISTINCT FROM (v.source_row_count > 1);

-- check: raw.required_keys_and_dates
-- description: Raw rows have CAMIS; dates parse; real rows have Inspection Type.
SELECT COUNT(*) AS failure_count
FROM validation_raw vr
WHERE vr.camis IS NULL
   OR vr.inspection_date IS NULL
   OR (
       vr.inspection_date <> DATE '1900-01-01'
       AND vr.inspection_type IS NULL
   );

-- check: raw.date_and_code_partitions
-- description: Raw rows partition into placeholder/real dates and coded/null-code real rows.
WITH counts AS (
    SELECT
        COUNT(*) AS raw_rows,
        COUNT(*) FILTER (WHERE inspection_date = DATE '1900-01-01') AS placeholders,
        COUNT(*) FILTER (WHERE inspection_date <> DATE '1900-01-01') AS real_rows,
        COUNT(*) FILTER (
            WHERE inspection_date <> DATE '1900-01-01' AND violation_code IS NOT NULL
        ) AS coded_rows,
        COUNT(*) FILTER (
            WHERE inspection_date <> DATE '1900-01-01' AND violation_code IS NULL
        ) AS null_code_rows
    FROM validation_raw
)
SELECT CASE
    WHEN raw_rows = placeholders + real_rows
     AND real_rows = coded_rows + null_code_rows THEN 0 ELSE 1
END AS failure_count
FROM counts;

-- check: raw.metadata_row_count
-- description: Independently read Raw row count agrees with immutable Snapshot metadata.
SELECT CASE WHEN COUNT(*) = c.raw_metadata_row_count THEN 0 ELSE 1 END AS failure_count
FROM validation_raw vr
CROSS JOIN validation_context c
GROUP BY c.raw_metadata_row_count;

-- check: raw.restaurant_functional_dependencies
-- description: Restaurant-level source attributes have no conflicting non-null values per CAMIS.
SELECT COUNT(*) AS failure_count
FROM (
    SELECT camis
    FROM validation_raw
    GROUP BY camis
    HAVING COUNT(DISTINCT dba) > 1
        OR COUNT(DISTINCT boro) > 1
        OR COUNT(DISTINCT building) > 1
        OR COUNT(DISTINCT street) > 1
        OR COUNT(DISTINCT zipcode) > 1
        OR COUNT(DISTINCT phone) > 1
        OR COUNT(DISTINCT cuisine_description) > 1
        OR COUNT(DISTINCT latitude) > 1
        OR COUNT(DISTINCT longitude) > 1
) conflicts;

-- check: raw.inspection_functional_dependencies
-- description: Inspection-level Action, Score, Grade, and Grade Date have one state per candidate key.
SELECT COUNT(*) AS failure_count
FROM (
    SELECT camis, inspection_date, inspection_type
    FROM validation_raw
    WHERE inspection_date <> DATE '1900-01-01'
    GROUP BY camis, inspection_date, inspection_type
    HAVING COUNT(DISTINCT COALESCE(action, '<NULL>')) > 1
        OR COUNT(DISTINCT COALESCE(score_raw, '<NULL>')) > 1
        OR COUNT(DISTINCT COALESCE(grade, '<NULL>')) > 1
        OR COUNT(DISTINCT COALESCE(grade_date_raw, '<NULL>')) > 1
) conflicts;

-- check: raw.violation_functional_dependencies
-- description: A candidate Inspection plus code never maps to non-identical source rows.
SELECT COUNT(*) AS failure_count
FROM (
    SELECT camis, inspection_date, inspection_type, violation_code
    FROM validation_raw
    WHERE inspection_date <> DATE '1900-01-01' AND violation_code IS NOT NULL
    GROUP BY camis, inspection_date, inspection_type, violation_code
    HAVING COUNT(DISTINCT source_row_hash) > 1
) conflicts;

-- check: reconciliation.entity_counts
-- description: Clean entity counts equal Raw-derived distinct business grains.
WITH expected AS (
    SELECT
        COUNT(DISTINCT camis) AS restaurants,
        COUNT(DISTINCT (camis, inspection_date, inspection_type)) FILTER (
            WHERE inspection_date <> DATE '1900-01-01'
        ) AS inspections,
        COUNT(DISTINCT (camis, inspection_date, inspection_type, violation_code)) FILTER (
            WHERE inspection_date <> DATE '1900-01-01' AND violation_code IS NOT NULL
        ) AS violations
    FROM validation_raw
), actual AS (
    SELECT
        (SELECT COUNT(*) FROM restaurants r JOIN validation_context c USING (snapshot_id))
            AS restaurants,
        (SELECT COUNT(*) FROM inspections i JOIN validation_context c USING (snapshot_id))
            AS inspections,
        (SELECT COUNT(*) FROM violations v JOIN validation_context c USING (snapshot_id))
            AS violations
)
SELECT CASE WHEN expected = actual THEN 0 ELSE 1 END AS failure_count
FROM expected, actual;

-- check: reconciliation.source_row_counts
-- description: Entity lineage sums independently reconcile to Raw row partitions.
WITH raw_counts AS (
    SELECT
        COUNT(*) AS restaurant_rows,
        COUNT(*) FILTER (WHERE inspection_date <> DATE '1900-01-01') AS inspection_rows,
        COUNT(*) FILTER (
            WHERE inspection_date <> DATE '1900-01-01' AND violation_code IS NOT NULL
        ) AS violation_rows
    FROM validation_raw
), clean_counts AS (
    SELECT
        (SELECT SUM(r.source_row_count)
         FROM restaurants r JOIN validation_context c USING (snapshot_id)) AS restaurant_rows,
        (SELECT SUM(i.source_row_count)
         FROM inspections i JOIN validation_context c USING (snapshot_id)) AS inspection_rows,
        (SELECT SUM(v.source_row_count)
         FROM violations v JOIN validation_context c USING (snapshot_id)) AS violation_rows
)
SELECT CASE WHEN raw_counts = clean_counts THEN 0 ELSE 1 END AS failure_count
FROM raw_counts, clean_counts;

-- check: reconciliation.restaurant_mapping
-- description: Every Restaurant key, representative source attributes, and lineage count match Raw.
WITH expected AS (
    SELECT
        camis,
        MIN(dba) AS dba,
        MIN(boro) AS boro,
        MIN(building) AS building,
        MIN(street) AS street,
        MIN(zipcode) AS zipcode,
        MIN(phone) AS phone,
        MIN(cuisine_description) AS cuisine_description,
        MAX(record_date) AS record_date,
        COUNT(*)::BIGINT AS source_row_count,
        COUNT(*) FILTER (WHERE inspection_date <> DATE '1900-01-01') = 0
            AS not_yet_inspected
    FROM validation_raw
    GROUP BY camis
), actual AS (
    SELECT r.* FROM restaurants r JOIN validation_context c USING (snapshot_id)
)
SELECT COUNT(*) AS failure_count
FROM expected e
FULL JOIN actual a USING (camis)
WHERE e.camis IS NULL OR a.camis IS NULL
   OR e.dba IS DISTINCT FROM a.dba
   OR e.boro IS DISTINCT FROM a.boro
   OR e.building IS DISTINCT FROM a.building
   OR e.street IS DISTINCT FROM a.street
   OR e.zipcode IS DISTINCT FROM a.zipcode
   OR e.phone IS DISTINCT FROM a.phone
   OR e.cuisine_description IS DISTINCT FROM a.cuisine_description
   OR e.record_date IS DISTINCT FROM a.record_date
   OR e.source_row_count IS DISTINCT FROM a.source_row_count
   OR e.not_yet_inspected IS DISTINCT FROM a.not_yet_inspected;

-- check: reconciliation.inspection_mapping
-- description: Every Raw candidate Inspection maps to the deterministic clean ID and lineage count.
WITH expected AS (
    SELECT
        camis,
        inspection_date,
        inspection_type,
        'insp_' || SUBSTR(
            SHA256(TO_JSON(LIST_VALUE(
                camis, STRFTIME(inspection_date, '%Y-%m-%d'), inspection_type
            ))), 1, 32
        ) AS inspection_id,
        COUNT(*)::BIGINT AS source_row_count
    FROM validation_raw
    WHERE inspection_date <> DATE '1900-01-01'
    GROUP BY camis, inspection_date, inspection_type
), actual AS (
    SELECT i.* FROM inspections i JOIN validation_context c USING (snapshot_id)
)
SELECT COUNT(*) AS failure_count
FROM expected e
FULL JOIN actual a USING (camis, inspection_date, inspection_type)
WHERE e.camis IS NULL OR a.camis IS NULL
   OR e.inspection_id IS DISTINCT FROM a.inspection_id
   OR e.source_row_count IS DISTINCT FROM a.source_row_count;

-- check: reconciliation.violation_mapping
-- description: Every coded Raw group maps to the deterministic clean ID, count, and canonical hash.
WITH expected_base AS (
    SELECT
        camis,
        inspection_date,
        inspection_type,
        'insp_' || SUBSTR(
            SHA256(TO_JSON(LIST_VALUE(
                camis, STRFTIME(inspection_date, '%Y-%m-%d'), inspection_type
            ))), 1, 32
        ) AS inspection_id,
        violation_code,
        MIN(source_row_hash) AS source_row_hash,
        COUNT(*)::BIGINT AS source_row_count
    FROM validation_raw
    WHERE inspection_date <> DATE '1900-01-01' AND violation_code IS NOT NULL
    GROUP BY camis, inspection_date, inspection_type, violation_code
), expected AS (
    SELECT
        inspection_id,
        violation_code,
        'viol_' || SUBSTR(
            SHA256(TO_JSON(LIST_VALUE(inspection_id, violation_code))), 1, 32
        ) AS violation_id,
        source_row_hash,
        source_row_count
    FROM expected_base
), actual AS (
    SELECT v.* FROM violations v JOIN validation_context c USING (snapshot_id)
)
SELECT COUNT(*) AS failure_count
FROM expected e
FULL JOIN actual a USING (inspection_id, violation_code)
WHERE e.inspection_id IS NULL OR a.inspection_id IS NULL
   OR e.violation_id IS DISTINCT FROM a.violation_id
   OR e.source_row_hash IS DISTINCT FROM a.source_row_hash
   OR e.source_row_count IS DISTINCT FROM a.source_row_count;

-- check: reconciliation.canonical_violation_equation
-- description: Canonical Violations equal coded Raw rows minus exact-duplicate surplus.
WITH raw_counts AS (
    SELECT
        COUNT(*) AS coded_rows,
        COUNT(*) - COUNT(DISTINCT (
            camis, inspection_date, inspection_type, violation_code
        )) AS duplicate_surplus
    FROM validation_raw
    WHERE inspection_date <> DATE '1900-01-01' AND violation_code IS NOT NULL
), clean_count AS (
    SELECT COUNT(*) AS violations
    FROM violations v JOIN validation_context c USING (snapshot_id)
)
SELECT CASE
    WHEN violations = coded_rows - duplicate_surplus THEN 0 ELSE 1
END AS failure_count
FROM raw_counts, clean_count;
