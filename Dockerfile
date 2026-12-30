# Image with Calibre for the EPUB step. Ubuntu 24.04 ships Calibre 7.6 (the version
# the recipe is tested with) and Python 3.12.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    QT_QPA_PLATFORM=offscreen \
    PYTHONUNBUFFERED=1 \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

RUN apt-get update \
    && apt-get install -y --no-install-recommends calibre python3 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
COPY recipes ./recipes
COPY feeds.yaml ./
RUN uv sync --locked --no-dev

ENTRYPOINT ["kindle-newspaper"]
CMD ["--help"]
