# TIGER AI Backend

## Requirements
- Python 3.11 or newer
- pip

## Install
```bash
python -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements-dev.txt
```

On Windows, activate with `.venv\\Scripts\\activate`.

## Run API
From the repository root:

```bash
uvicorn app.main:app --app-dir backend --reload
```

Health check: `http://127.0.0.1:8000/health`

Interactive API docs: `http://127.0.0.1:8000/docs`

## Run tests
From the repository root:

```bash
pytest backend/tests
```

The health endpoint is the only implemented API at this checkpoint. No agent execution or model integration is claimed yet.
