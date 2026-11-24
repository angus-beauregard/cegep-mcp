.PHONY: verify lint typecheck test install

PYTHON := .venv/bin/python
PIP    := .venv/bin/pip

install:
	python3 -m venv .venv
	$(PIP) install -e ".[dev]"
	.venv/bin/playwright install chromium
	.venv/bin/pre-commit install

lint:
	.venv/bin/ruff check src tests

typecheck:
	.venv/bin/mypy src

test:
	.venv/bin/pytest tests/unit tests/contract -x -q

secret-scan:
	.venv/bin/detect-secrets scan --baseline .secrets.baseline

verify: lint typecheck test secret-scan
	@echo "✓ verify passed"

# Gate 0 only — explore live (requires saved session)
explore:
	$(PYTHON) -m cegep_mcp.scraper.explore
