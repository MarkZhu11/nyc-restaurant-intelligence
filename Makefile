.PHONY: bootstrap tool-versions verify validate pipeline
.PHONY: enrichment enrichment-geography
.PHONY: check-supabase publish-supabase publish-enrichment
.PHONY: test-web test-e2e build-web verify-web serve-web

PYTHON ?= .venv/bin/python
GH ?= $(CURDIR)/.tools/bin/gh
SUPABASE ?= $(CURDIR)/node_modules/.bin/supabase

bootstrap:
	./scripts/bootstrap_dev_tools.sh

tool-versions:
	$(GH) --version
	$(SUPABASE) --version
	$(PYTHON) --version

verify:
	$(PYTHON) -m pip check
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

check-supabase:
	$(PYTHON) -m src.check_supabase

publish-supabase:
	$(PYTHON) -m src.publish_supabase

publish-enrichment:
	$(PYTHON) -m src.publish_enrichment

test-web:
	npm run test:web

test-e2e:
	npm run test:e2e

build-web:
	npm run build:web

verify-web: test-web build-web test-e2e

serve-web:
	npm run serve:web
