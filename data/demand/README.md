# Demand inputs for Neighborhood Opportunity

Small pre-aggregated public files read by `src/demand_signals.py`. They are not committed
(see `.gitignore`); the artifact records each file's SHA-256 under `input_sha256`.

## `lodes_wac_tract_<year>.csv`

- Source: LEHD LODES 8, Workplace Area Characteristics, New York, all jobs (`S000`, `JT00`):
  `https://lehd.ces.census.gov/data/lodes/LODES8/ny/wac/ny_wac_S000_JT00_<year>.csv.gz`
- Build: keep blocks in the five NYC counties (36005, 36047, 36061, 36081, 36085), take the
  first 11 digits of `w_geocode` as the 2020 tract, and sum.
- Columns: `tract_geoid`, `jobs_total` (C000), `jobs_food_accommodation` (CNS18),
  `jobs_retail` (CNS07), `lodes_year`.
- 2024 build (2026-11-29): 25,489 blocks, 2,305 tracts, 4,835,447 jobs.

## `mta_station_ridership_12m.csv`

- Source: NY Open Data `5wq4-mkjj`, "MTA Subway Hourly Ridership: Beginning 2025".
- Build: one SoQL group-by on the server over the last 12 complete months, one row per
  `station_complex_id` with its latitude, longitude and summed `ridership`.
- Columns: `station_complex_id`, `station_complex`, `borough`, `latitude`, `longitude`,
  `ridership_12m`, `window_start`, `window_end`, `dataset_id`.
- 2026-11-29 build: 2025-11-01 to 2026-10-31, 428 station complexes, 1,334,727,833 entries.
