# What changed: snapshot comparison (tool 07)

Compares two validated DOHMH snapshots (`data/staging/<snapshot_id>`) and shows what changed
between data updates. Page: `tools/changes/index.html`. Artifact: `reports/snapshot_changes.json`.

```bash
make snapshot-changes                      # two newest snapshots under data/staging
make snapshot-changes PREVIOUS=data/staging/20261104T160158Z CURRENT=data/staging/20261129T041553Z
make trend-dashboard                       # validates the artifact and copies it into dist
```

## Definitions (single source: `src/snapshot_changes.py`)

| Term | Definition |
|---|---|
| Added inspection | `inspection_id` (CAMIS + date + type) in the current snapshot only. Split into those dated after the previous snapshot's last inspection date and earlier records DOHMH added late. |
| Revised inspection | Same `inspection_id`, different grade, score or action. |
| Retired inspection | In the previous snapshot only. Either the restaurant is still listed (mostly old records leaving DOHMH's rolling window) or the restaurant itself is no longer listed. |
| Current grade | Latest A, B or C by grade date. Z, P and N are not grades for this purpose. |
| Grade change | Restaurant in both snapshots whose current grade differs. Improved = toward A. |
| Closure | Added inspection whose action is "Establishment Closed by DOHMH" or "re-closed". `reopened_on` is the first later "re-opened" action, if any. |
| New listing / no longer listed | CAMIS present in only one snapshot. A new CAMIS can be a new owner at an old address. |

`validate_report` fails closed when list lengths, the grade matrix, borough totals or the
inspection count reconciliation (previous + added − retired = current) do not add up. Both
snapshots must be load eligible and their Parquet hashes must match their transform manifests.

## First run (2026-11-29)

20261104T160158Z (data through 2026-10-29) → 20261129T041553Z (data through 2026-11-25):
2,295 added inspections (2,082 new, 213 late records), 211 grade changes (117 improved,
94 worsened), 27 DOHMH closures (15 re-opened), 353 new listings (340 not yet inspected),
219 restaurants no longer listed, 2,135 retired inspection records.

## Deploying

The page is static and needs no Supabase change. Restaurant names link to the risk analyzer,
which reads the published Supabase snapshot. Publish the newer snapshot at the same time, or
links to newly listed restaurants will not resolve.
