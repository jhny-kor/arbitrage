FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1

COPY pyproject.toml README.md alembic.ini ./
COPY migrations ./migrations
COPY src ./src

RUN uv pip install --system .

EXPOSE 8000

CMD ["sh", "-c", "alembic upgrade head && uvicorn arbiscope.main:app --host 0.0.0.0 --port 8000"]
