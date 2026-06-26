# Secret Santa

A Secret Santa draw app with family constraints and a configurable no-repeat window across years.

## Overview

Assign gift recipients across a group while ensuring no one is paired with a family member or a recent repeat, based on a configurable history window.

## Dependencies

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) — install via `curl -LsSf https://astral.sh/uv/install.sh | sh` or `brew install uv`

## How to Run

```bash
# Install dependencies
uv sync

# Start the server
PYTHONPATH=src uv run uvicorn server:app --reload
```

Open [http://localhost:8000](http://localhost:8000).

## Run Tests

```bash
# Install dev dependencies (includes pytest)
uv sync --group dev

uv run pytest
```

## Backend Architecture

- **FastAPI** — REST API under `/api/`
- **SQLAlchemy** — in-memory SQLite via ORM models
- **server.py** — Controls all the routes and call the secret santa engine accordinly
- **secret_santa.py** — Matching engine and containers for all data
- **db.py** — Data storage layer

## Frontend

Entirely vibecoded — Alpine.js with plain HTML/CSS, served as static files by FastAPI. Nothing to build or compile. I took some liberties with the UI.
