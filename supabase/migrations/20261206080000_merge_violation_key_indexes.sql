-- Merge two btree indexes on public.violations that share the same key columns.
--
-- violations_candidate_key      unique (snapshot_id, inspection_id, violation_code)       ~31 MB
-- violations_inspection_cover_idx      (snapshot_id, inspection_id, violation_code)
--                                       include (critical_flag, violation_description)   ~80 MB
--
-- One unique constraint with the same INCLUDE columns serves both the uniqueness check and
-- the index-only scans the serving views use, so query plans keep the same shape and the
-- database is about 31 MB smaller (production measured 2026-12-06).
--
-- The cover index is dropped first so the rebuild never needs room for all three at once.

drop index if exists public.violations_inspection_cover_idx;

alter table public.violations drop constraint if exists violations_candidate_key;

alter table public.violations
    add constraint violations_candidate_key
    unique (snapshot_id, inspection_id, violation_code)
    include (critical_flag, violation_description);

comment on constraint violations_candidate_key on public.violations is
    'Candidate key; INCLUDE columns let the comparison and risk views read critical_flag and '
    'violation_description without a heap fetch (replaces violations_inspection_cover_idx).';
