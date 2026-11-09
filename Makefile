.PHONY: bootstrap tool-versions verify validate pipeline check-supabase publish-supabase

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

check-supabase:
	$(PYTHON) -m src.check_supabase

publish-supabase:
	$(PYTHON) -m src.publish_supabase
