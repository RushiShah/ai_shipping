FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
# The layout matches the repository: the default file storage path is relative to it.
WORKDIR /srv/apps/api
ENV UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 DOCUMENT_STORAGE_DIR=/srv/var/documents
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY alembic.ini ./
COPY migrations migrations
COPY app app
RUN useradd --system --uid 10001 app && mkdir -p /srv/var/documents && chown -R app /srv/var
USER app
ENV PATH=/srv/apps/api/.venv/bin:$PATH
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
