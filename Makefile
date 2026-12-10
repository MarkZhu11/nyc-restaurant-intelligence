.PHONY: setup bootstrap doctor deployment-check configure tool-versions verify validate pipeline
.PHONY: enrichment enrichment-geography market-trends outdoor-dining attention-signals two-sided-trends weekly-market-trends trend-discovery discovery-history trend-discovery-benchmark audit-trend-discovery
.PHONY: test-web test-e2e build-web verify-web serve-web nta-boundaries
.PHONY: neighborhood-opportunity publish-neighborhood-opportunity risk-model publish-risk-model
.PHONY: snapshot-changes
.PHONY: assistant-corpus
.PHONY: architecture-diagram final-summary
.PHONY: complaints-311 risk-backtest-311 neighborhood-triage publish-complaints-311 replace-snapshot
.PHONY: public-context public-context-replay
.PHONY: trend-dashboard trend-api check-supabase publish-supabase publish-enrichment publish-market-trends publish-weekly-market-trends publish-trend-discovery

PYTHON ?= .venv/bin/python
GH ?= $(CURDIR)/.tools/bin/gh
SUPABASE ?= $(CURDIR)/node_modules/.bin/supabase

# One command for a fresh checkout (macOS or Linux). WITH_BROWSERS=1 also installs Chromium.
setup:
	./scripts/bootstrap_dev_tools.sh

bootstrap: setup

# Tools, config/deployment.json, .env and (with GITHUB=1) GitHub Actions secrets.
doctor:
	$(PYTHON) -m src.doctor $(if $(GITHUB),--github)

deployment-check:
	$(PYTHON) -m src.deployment_config check

# Move the project to other accounts, e.g.
#   make configure ARGS="--supabase-url https://<ref>.supabase.co --site-url https://<name>.<acct>.workers.dev --worker-name <name> --publishable-key sb_publishable_..."
configure:
	$(PYTHON) -m src.deployment_config apply $(ARGS)

tool-versions:
	$(GH) --version
	$(SUPABASE) --version
	$(PYTHON) --version

verify:
	$(PYTHON) -m pip check
	$(PYTHON) -m src.deployment_config check
	$(PYTHON) -m src.smoke_test
	$(PYTHON) -m pytest
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

validate:
	$(PYTHON) -m src.validate

pipeline:
	$(PYTHON) -m src.pipeline --snapshot latest

enrichment:
	$(PYTHON) -m src.enrichment --extract

enrichment-geography:
	$(PYTHON) -m src.enrichment --extract --allow-missing-acs

market-trends:
	$(PYTHON) -m src.market_trends

# Runs the production outdoor-dining views on a local snapshot (embedded Postgres).
# Usage: make outdoor-dining SNAPSHOT_DIR=data/staging/<id> ENRICHMENT_DIR=data/enrichment/staging/<id>
outdoor-dining:
	$(PYTHON) -m src.outdoor_dining_opportunity --snapshot $(SNAPSHOT_DIR) --enrichment $(ENRICHMENT_DIR)

attention-signals:
	$(PYTHON) -m src.attention_signals

weekly-market-trends:
	$(PYTHON) -m src.weekly_market_trends --extract

trend-discovery:
	$(PYTHON) -m src.candidate_weekly_metrics --extract

discovery-history:
	$(PYTHON) -m src.discovery_history_backfill

trend-discovery-benchmark:
	$(PYTHON) -m src.discovery_benchmark

audit-trend-discovery:
	$(PYTHON) -m src.audit_trend_discovery_production

publish-discovery-history:
	$(PYTHON) -m src.discovery_history_backfill --bundle $${DISCOVERY_HISTORY_BUNDLE:?set DISCOVERY_HISTORY_BUNDLE} --publish

public-context:
	$(PYTHON) -m src.public_context --extract

public-context-replay:
	$(PYTHON) -m src.public_context

two-sided-trends:
	$(PYTHON) -m src.two_sided_trends

neighborhood-opportunity:
	$(PYTHON) -m src.neighborhood_opportunity

publish-neighborhood-opportunity:
	$(PYTHON) -m src.publish_neighborhood_opportunity

# Compare the two newest validated snapshots under data/staging (or PREVIOUS=... CURRENT=...).
snapshot-changes:
	$(PYTHON) -m src.snapshot_changes $(if $(PREVIOUS),--previous $(PREVIOUS)) $(if $(CURRENT),--current $(CURRENT))

assistant-corpus:
	$(PYTHON) -m src.build_assistant_corpus

# Usage: make risk-model SNAPSHOT_DIR=data/staging/<id> ENRICHMENT_DIR=data/enrichment/staging/<id>
risk-model:
	$(PYTHON) -m src.risk_model --snapshot $(SNAPSHOT_DIR) --enrichment $(ENRICHMENT_DIR)

# Usage: make publish-risk-model SCORES_DIR=output/risk_model/<snapshot_id>
publish-risk-model:
	$(PYTHON) -m src.publish_risk_model --scores $(SCORES_DIR)

trend-dashboard:
	$(PYTHON) -m src.build_trend_dashboard

trend-api: trend-dashboard
	$(PYTHON) -m src.trend_api

check-supabase:
	$(PYTHON) -m src.check_supabase

publish-supabase:
	$(PYTHON) -m src.publish_supabase

publish-enrichment:
	$(PYTHON) -m src.publish_enrichment

publish-market-trends:
	$(PYTHON) -m src.publish_market_trends

publish-weekly-market-trends:
	$(PYTHON) -m src.publish_weekly_market_trends

publish-trend-discovery:
	$(PYTHON) -m src.publish_trend_discovery

test-web:
	npm run test:web

test-e2e:
	npm run test:e2e

build-web:
	npm run build:web

verify-web: test-web build-web test-e2e

serve-web:
	npm run serve:web

# Simplified 2020 NTA outlines for the web maps (web/data/nta2020.json).
# Usage: make nta-boundaries NTA_GEOJSON=data/enrichment/raw/<date>/<run>/nta2020.geojson
nta-boundaries:
	$(PYTHON) scripts/build_nta_boundaries.py $${NTA_GEOJSON:?set NTA_GEOJSON}

complaints-311:
	$(PYTHON) -m src.complaints_311 --extract --build --snapshot $${SNAPSHOT:?set SNAPSHOT} --enrichment $${ENRICHMENT:?set ENRICHMENT}

risk-backtest-311:
	$(PYTHON) -m src.risk_backtest_311 --snapshot $${SNAPSHOT:?set SNAPSHOT} --complaints $${COMPLAINTS:?set COMPLAINTS}

neighborhood-triage:
	$(PYTHON) -m src.neighborhood_triage --snapshot $${SNAPSHOT:?set SNAPSHOT} --enrichment $${ENRICHMENT:?set ENRICHMENT} --complaints $${COMPLAINTS:?set COMPLAINTS}

publish-complaints-311:
	$(PYTHON) -m src.publish_complaints_311 --build $${COMPLAINTS:?set COMPLAINTS}

# Swap the published restaurant snapshot (docs/replace_snapshot.md). Pass the arguments in ARGS:
#   make replace-snapshot ARGS="--transform-dir data/staging/<new> --enrichment-dir <dir> --dry-run"
replace-snapshot:
	$(PYTHON) -m src.replace_snapshot $(ARGS)

# Master architecture diagram (Draw.io, SVG, PNG) and the final mentor summary PDF.
# PNG export needs cairosvg; the PDF needs the markdown package and Chrome or Chromium.
architecture-diagram:
	$(PYTHON) scripts/build_architecture_diagram.py

final-summary: architecture-diagram
	$(PYTHON) scripts/build_final_summary_pdf.py
