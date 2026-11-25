PYTHON ?= .venv/bin/python

.PHONY: verify docker-verify install
install:
	python3 -m venv .venv
	$(PYTHON) -m pip install -e '.[dev]'
	$(PYTHON) -m playwright install --with-deps --only-shell chromium
verify:
	$(PYTHON) -m ruff check src tests fake_omnivox scripts
	$(PYTHON) -m ruff format --check src tests fake_omnivox scripts
	$(PYTHON) -m mypy src
	$(PYTHON) scripts/gen_docs.py --check
	$(PYTHON) -m pytest -q
	$(PYTHON) scripts/secret_scan.py

docker-verify:
	docker build --target test -t cegep-mcp-test .
	docker run --rm cegep-mcp-test
