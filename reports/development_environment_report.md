# Development Environment Integration Report

Date: 2026-11-09 (America/New_York)

## Status

The Python pipeline, Local-to-Supabase path, and both CLI accounts are
operational and verified. The Supabase project is linked, its local/remote
migration history is aligned, and the tested integration changes are committed
and pushed to GitHub.

## Configuration

| Area | Result |
|---|---|
| Git | 2.54.0; repository and HTTPS origin present |
| GitHub CLI | 2.103.3, project-local under ignored `.tools/` |
| Supabase CLI | 3.1.0, pinned in `package-lock.json` |
| Python | 3.12.10 in `.venv`; dependency check passed |
| Supabase PostgreSQL | Project healthy; PostgreSQL 17.11 |
| Secrets | `.env` exists with mode `0600` and is ignored |
| Database URL | Present and verified; value never recorded in this report |
| Supabase schema | Four RLS-enabled publication tables present |
| Migration files | Baseline `20261109211133` aligned locally and remotely |
| Docker | Not installed; not required for the verified remote-database workflow |

The ignored paths include `.env`, `data/raw/`, `data/staging/`,
`data/processed/`, DuckDB/DB files, `node_modules/`, `.tools/`, and
`supabase/.temp/`. A credential-pattern scan of repository content found no
candidate secrets.

## Verification results

| Test | Result |
|---|---|
| `make verify` | PASS: pip check, smoke test, 60 pytest tests, Ruff lint and format |
| Existing local pipeline | PASS: 294,707 raw rows; 31,422 restaurants; 92,767 inspections; 287,430 violations |
| PostgreSQL read-only connection | PASS |
| First Supabase publication | PASS: one transaction committed |
| Repeated publication | PASS: detected as already published; no duplicate load |
| Remote row counts | PASS: counts match the local validated snapshot |
| Remote referential integrity | PASS: zero orphan inspections and violations |
| RLS | PASS: enabled on all four publication tables |
| Supabase project health | PASS: `ACTIVE_HEALTHY`; Health Advisor has no findings |
| GitHub CLI identity/access | PASS: `MarkZhu11`, repository `ADMIN` |
| Supabase CLI link/migration list | PASS: target project linked; histories aligned |
| Git commit/push | PASS: `codex/supabase-integration`, commit `b0755d7` |

The Security Advisor reports one pre-existing project-level warning:
`public.rls_auto_enable()` is a `SECURITY DEFINER` function executable by
`anon` and `authenticated`. It was not changed because this task does not
authorize unrelated production-function changes. The four publication tables
have no public grants or policies, by design.

## Standard workflow

```bash
# One-time/bootstrap
make bootstrap
cp .env.example .env
./.tools/bin/gh auth login --hostname github.com --git-protocol https --web
./node_modules/.bin/supabase login
./node_modules/.bin/supabase link --project-ref imxisobtuataudxfpuyf

# Start daily work
git pull --ff-only
make verify
make pipeline
make check-supabase

# Publish only a validated snapshot
make publish-supabase

# Create and review schema changes
./node_modules/.bin/supabase migration new descriptive_change_name
./node_modules/.bin/supabase db push --remote --dry-run
./node_modules/.bin/supabase db push --remote
./node_modules/.bin/supabase migration list --remote

# Deliver changes
git status
git add <reviewed-files>
git commit -m "Describe the change"
git push -u origin <feature-branch>
```

Do not edit an applied migration or commit local credentials and data artifacts.
Use a new forward migration and review the remote dry run before applying it.
