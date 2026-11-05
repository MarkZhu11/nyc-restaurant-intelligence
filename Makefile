.PHONY: verify validate pipeline

PYTHON ?= .venv/bin/python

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
