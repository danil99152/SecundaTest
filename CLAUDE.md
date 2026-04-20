# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# Run the app
fastapi run main.py
# or with auto-reload
uvicorn main:app --reload

# Test endpoints (using PyCharm HTTP client or curl)
curl http://127.0.0.1:8000/
curl http://127.0.0.1:8000/hello/World
```

The virtual environment is at `.venv/` (Python 3.13). No build step required.

## Behavior

Before answering, estimate the uncertainty of the answer. If it's greater than 0.1, ask clarifying questions until it drops to 0.1 or lower. If something is unknown, state it frankly. Prioritize truth above all else and respond as a domain expert.

## Architecture

Single-file FastAPI app (`main.py`). All routes live there — no separate routers, models, or services. `test_main.http` contains manual HTTP tests for PyCharm's HTTP client.

**Stack:** FastAPI 0.136, Uvicorn 0.44, Pydantic 2.x, Python 3.13.
