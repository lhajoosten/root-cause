FROM python:3.14.11-slim-bookworm@sha256:4d84f2ac464feeb211ba2fdc3e8766446938404b01ab71b16171404119d20b85 AS base
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

FROM base AS build
COPY pyproject.toml uv.lock ./
COPY src ./src
RUN echo 'uv==0.13.15 --hash=sha256:58264a947daa2a6da71cd7d63542c0cb3369e70aec905fa13d936d7c67c93b28' > /tmp/uv.txt \
    && pip install --no-cache-dir --require-hashes -r /tmp/uv.txt \
    && uv sync --locked --no-dev --no-editable --no-python-downloads --python /usr/local/bin/python

FROM base
COPY --from=build /app/.venv /app/.venv
USER 10001:10001
ENTRYPOINT ["/app/.venv/bin/root-cause"]
CMD ["--help"]
