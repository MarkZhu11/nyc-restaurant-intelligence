# Reports

Final internship deliverables (25 Nov 2026):

- `Gateway_Solutions_NYC_Restaurant_Intelligence_Final_Summary.pdf`: mentor-facing project summary,
  rendered from the `.md` file of the same name with `make final-summary`.
- `mentor_questions.md`: prioritized decisions needed from the mentor, with defaults.
- Architecture diagram sources and exports: `docs/architecture/`.

Generated and reviewed profiling outputs are stored here:

- `raw_profile.md` / `raw_profile.json`: full-snapshot quality metrics.
- `model_key_conflicts.md`: Inspection candidate-key and entity consistency checks.
- `stage*_completion_report.md`: stage acceptance evidence.
- `stage07_completion_report.md`: relational model, DuckDB DDL, key and constraint acceptance.
- `stage08_completion_report.md` / `stage08_reconciliation.json`: Transform acceptance and
  machine-readable full-snapshot reconciliation.
- `stage09_completion_report.md` / `stage09_load_report.json`: transactional DuckDB Load,
  idempotency and integrity acceptance.
- `stage10_completion_report.md` / `stage10_validation_report.json`: independent Validation,
  Raw-to-clean reconciliation, repeatability, and machine-readable results.
- `stage10_lineage_review.md`: reviewed source-row lineage evidence for six real Restaurants.
- `data_quality_report.md` / `data_quality_report.json`: Stage 11 cross-stage quality summary.
- `pipeline_run_report.json`: latest integrated Pipeline run, timing, reuse, and output manifest.
- `stage11_clean_environment_report.json`: locked clean-room tests, fresh run, and idempotent rerun.
- `stage11_completion_report.md`: final delivery acceptance and artifact index.

Raw and generated Staging data remain under ignored `data/raw/` and `data/staging/`
snapshot directories.
