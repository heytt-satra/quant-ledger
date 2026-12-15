ARG BASE=python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
FROM ${BASE} AS build
RUN apt-get update && apt-get install -y --no-install-recommends g++ && rm -rf /var/lib/apt/lists/*
RUN python -m pip install --no-cache-dir uv==0.13.15
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
COPY pyproject.toml uv.lock setup.py ./
COPY cpp cpp
COPY src src
RUN uv sync --locked --no-dev --no-editable && uv build --wheel --out-dir /wheel

FROM ${BASE}
ARG REVISION=local
LABEL org.opencontainers.image.source="https://github.com/heytt-satra/quant-ledger" \
      org.opencontainers.image.revision="${REVISION}"
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 HOME=/tmp QUANT_REVISION=${REVISION}
COPY --from=build /app/.venv /app/.venv
COPY --from=build /wheel /wheel
WORKDIR /workspace
USER 10001:10001
ENTRYPOINT ["quant-ledger"]
CMD ["--help"]
