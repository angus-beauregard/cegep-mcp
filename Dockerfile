FROM python:3.12-slim AS service
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CEGEP_MCP_HOME=/data
WORKDIR /app
COPY pyproject.toml LICENSE README.md ./
COPY src ./src
RUN python -m pip install --no-cache-dir --upgrade pip && python -m pip install --no-cache-dir .
RUN useradd --create-home --uid 10001 student && mkdir /data && chown student:student /data
USER student
ENTRYPOINT ["cegep-mcp"]
CMD ["serve"]

FROM service AS scraper
USER root
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/browsers
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 tesseract-ocr && playwright install --with-deps --only-shell chromium && chmod -R a+rX /opt/browsers && rm -rf /var/lib/apt/lists/*
USER student

FROM scraper AS test
USER root
COPY tests ./tests
COPY fixtures ./fixtures
COPY fake_omnivox ./fake_omnivox
COPY scripts ./scripts
COPY docs ./docs
COPY deploy ./deploy
COPY .github ./.github
COPY SECURITY.md CONTRIBUTING.md CHANGELOG.md Makefile ./
RUN pip install --no-cache-dir '.[dev]' && apt-get update && apt-get install -y --no-install-recommends git make && rm -rf /var/lib/apt/lists/* && git init && git add . && chown -R student:student /app
USER student
ENTRYPOINT ["make", "verify", "PYTHON=python"]
