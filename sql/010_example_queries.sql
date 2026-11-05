-- All examples use the most recently committed Snapshot load.

-- 1. Independent entity counts. Do not substitute Raw COUNT(*).
WITH latest AS (
    SELECT snapshot_id
    FROM loaded_snapshots
    ORDER BY loaded_at_utc DESC, snapshot_id DESC
    LIMIT 1
)
SELECT
    latest.snapshot_id,
    (SELECT COUNT(*) FROM restaurants r WHERE r.snapshot_id = latest.snapshot_id)
        AS restaurant_count,
    (SELECT COUNT(*) FROM inspections i WHERE i.snapshot_id = latest.snapshot_id)
        AS inspection_count,
    (SELECT COUNT(*) FROM violations v WHERE v.snapshot_id = latest.snapshot_id)
        AS violation_count
FROM latest;

-- 2. Independent restaurants by Borough.
WITH latest AS (
    SELECT snapshot_id
    FROM loaded_snapshots
    ORDER BY loaded_at_utc DESC, snapshot_id DESC
    LIMIT 1
)
SELECT COALESCE(r.boro, '<NULL>') AS boro, COUNT(*) AS restaurant_count
FROM restaurants r
JOIN latest USING (snapshot_id)
GROUP BY r.boro
ORDER BY restaurant_count DESC, boro;

-- 3. Inspection events by year and type.
WITH latest AS (
    SELECT snapshot_id
    FROM loaded_snapshots
    ORDER BY loaded_at_utc DESC, snapshot_id DESC
    LIMIT 1
)
SELECT
    EXTRACT(YEAR FROM i.inspection_date)::INTEGER AS inspection_year,
    i.inspection_type,
    COUNT(*) AS inspection_count
FROM inspections i
JOIN latest USING (snapshot_id)
GROUP BY inspection_year, i.inspection_type
ORDER BY inspection_year DESC, inspection_count DESC, i.inspection_type;

-- 4. Most frequent canonical violation codes.
WITH latest AS (
    SELECT snapshot_id
    FROM loaded_snapshots
    ORDER BY loaded_at_utc DESC, snapshot_id DESC
    LIMIT 1
)
SELECT v.violation_code, COUNT(*) AS violation_count
FROM violations v
JOIN latest USING (snapshot_id)
GROUP BY v.violation_code
ORDER BY violation_count DESC, v.violation_code
LIMIT 20;

-- 5. Independent restaurants by cuisine.
WITH latest AS (
    SELECT snapshot_id
    FROM loaded_snapshots
    ORDER BY loaded_at_utc DESC, snapshot_id DESC
    LIMIT 1
)
SELECT
    COALESCE(r.cuisine_description, '<NULL>') AS cuisine_description,
    COUNT(*) AS restaurant_count
FROM restaurants r
JOIN latest USING (snapshot_id)
GROUP BY r.cuisine_description
ORDER BY restaurant_count DESC, cuisine_description;
