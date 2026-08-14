FROM ghcr.io/astral-sh/uv:0.12.1 AS uv

FROM nvidia/cuda:12.9.2-cudnn-devel-ubuntu24.04 AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_INSTALL_DIR=/opt/uv/python \
    UV_PYTHON_BIN_DIR=/usr/local/bin \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    VISION_WORKBENCH_HOST=0.0.0.0 \
    VISION_WORKBENCH_HOME=/data \
    VISION_WORKBENCH_DATA_ROOT=/datasets \
    VISION_WORKBENCH_PORT=8765

RUN apt-get update \
    && apt-get install --no-install-recommends -y ca-certificates git libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 workbench \
    && mkdir -p /app /data /datasets \
    && chown -R workbench:workbench /app /data /datasets

COPY --from=uv /uv /uvx /bin/
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY backend/ ./backend/
RUN uv python install 3.12.13 \
    && uv sync --locked --no-dev --no-editable --extra ml --python 3.12.13

USER workbench
EXPOSE 8765
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=3)"]
CMD ["vision-workbench-api"]
