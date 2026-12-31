# Automated QA Testing Guide

This guide explains the automated testing architecture, local execution commands, GitHub Actions workflows, reporting format, and known limitations for **docker-containerization**.

---

## 1. Testing Architecture

```text
pytest.ini                         # Pytest discovery (tests/ + root test_chat.py) & markers
tests/
├── conftest.py                    # Shared offline mocks, live-test opt-in gates, benchmark JSON recorder
├── TESTING_GUIDE.md               # This guide
├── unit/
│   ├── test_validation.py         # Pydantic schema constraints & error-to-HTTP mapping
│   └── test_ollama_client.py      # Direct unit tests for backend.ollama HTTP client
├── health/
│   ├── test_api_health.py         # API liveness (/ and /health) vs dependency readiness
│   ├── test_database_health.py    # Supabase query availability, timeout/connect failures, live DB check
│   └── test_model_health.py       # Ollama connectivity, model availability, invalid model, timeouts
├── crud/
│   ├── test_sessions.py           # Session create/read/list/update/delete & title validation
│   ├── test_messages.py           # Message create/history/edit/delete & chronological order
│   └── test_data_integrity.py     # Session isolation, cascade delete, pagination, failure recovery
├── ai/
│   ├── test_ai_response.py        # Empty-response rejection, live generation, consistency cases
│   ├── test_context_retention.py  # Multi-turn history forwarding & live memory evaluation
│   ├── test_instruction_following.py # Deterministic format/structure evaluation cases
│   └── test_model_errors.py       # 404 model missing, connection failure, timeout, malformed JSON
├── performance/
│   ├── test_api_latency.py        # Offline FastAPI latency benchmarks (P50/P95/P99)
│   ├── test_ai_latency.py         # Live Ollama single & repeated latency + tokens/sec
│   ├── test_concurrent_requests.py# Offline API & live AI concurrency benchmarks
│   └── test_throughput.py         # Sustained RPS and AI tokens/sec benchmarks
├── security/
│   ├── test_input_validation.py   # Invalid UUIDs, malformed payloads, long inputs, injection strings
│   └── test_secret_exposure.py    # Error sanitization, env var non-exposure, report redaction
└── integration/
    ├── test_database_integration.py # Live isolated Supabase CRUD + cascade + outage behavior
    └── test_service_integration.py  # Live FastAPI + Supabase + Ollama service roundtrip & outage
```

The existing root-level `test_chat.py` is preserved untouched and automatically included by `pytest.ini`.

---

## 2. Test Categories & Markers

| Marker | Description | Requires Live Services? |
|---|---|---|
| `unit` | Isolated unit tests for schemas and Ollama client | No |
| `health` | API liveness, DB readiness, and model health checks | No (except marked live tests) |
| `crud` | Full session/message CRUD and data integrity | No |
| `security` | Input validation, error sanitization, secret redaction | No |
| `performance` | Latency (avg/min/max/P50/P95/P99), concurrency, RPS, tokens/sec | Offline API: No; Live AI: Yes |
| `live_ai` | Real Ollama inference, context retention, instruction following | Yes (opt-in) |
| `integration` | Dedicated test Supabase project and/or live Ollama | Yes (opt-in) |

**Safety default:** Running `python -m pytest` with no extra flags automatically **skips** `@pytest.mark.live_ai` and `@pytest.mark.integration` tests so live services and databases are never hit accidentally.

---

## 3. Installation Requirements

```powershell
# Using the repository virtual environment (Windows PowerShell)
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt pytest
```

On Linux/macOS:
```bash
python -m pip install -r backend/requirements.txt pytest
```

---

## 4. Running Tests Locally

### Run all offline tests (CI equivalent, includes `test_chat.py`)
```powershell
python -m pytest -m "not live_ai and not integration" -v
```

### Run individual categories
```powershell
python -m pytest tests/unit -v
python -m pytest tests/health -v
python -m pytest tests/crud -v
python -m pytest tests/security -v
python -m pytest tests/ai -m "not live_ai" -v
python -m pytest tests/performance -m "performance and not live_ai" -v
python -m pytest test_chat.py -v
```

### Run Live AI tests (requires running Ollama + installed model)
```powershell
$env:LIVE_OLLAMA_BASE_URL = "http://localhost:11434"
$env:LIVE_OLLAMA_MODEL = "qwen2.5-coder:1.5b"
python -m pytest tests/ai -m live_ai -v
```

### Run Performance benchmarks
Offline API benchmarks:
```powershell
python -m pytest tests/performance -m "performance and not live_ai" --benchmark-output=test-reports/api-benchmarks.json -v
```

Live AI + API benchmarks (configurable request count, concurrency, warm-up, and thresholds):
```powershell
$env:LIVE_OLLAMA_BASE_URL = "http://localhost:11434"
$env:LIVE_OLLAMA_MODEL = "qwen2.5-coder:1.5b"
$env:PERF_AI_MAX_P95_S = "60"
python -m pytest tests/performance -m performance --run-live-ai `
  --ai-requests 5 --ai-concurrency 2 --ai-warmup 1 `
  --junitxml=test-reports/performance-junit.xml `
  --benchmark-output=test-reports/performance-benchmarks.json -v
```

### Run Database & Service Integration tests (dedicated test Supabase project only)
Never point these variables at production data:
```powershell
$env:TEST_SUPABASE_URL = "https://<your-test-project>.supabase.co"
$env:TEST_SUPABASE_KEY = "<your-test-secret-key>"
$env:LIVE_OLLAMA_BASE_URL = "http://localhost:11434"
$env:LIVE_OLLAMA_MODEL = "qwen2.5-coder:1.5b"
python -m pytest tests/integration -m integration --junitxml=test-reports/integration-junit.xml -v
```

---

## 5. GitHub Actions Workflows

| Workflow | File | Triggers | Runner |
|---|---|---|---|
| **CI** | `.github/workflows/ci.yml` | Push (`main`, `develop`), PR (`main`), manual | `ubuntu-latest` |
| **Integration Tests** | `.github/workflows/integration.yml` | Manual, weekly schedule (never PRs) | `ubuntu-latest` |
| **AI Performance & Benchmarks** | `.github/workflows/performance.yml` | Manual, weekly schedule | `[self-hosted, linux, ollama]` |

### Required GitHub Secrets & Variables

- **`integration.yml` Secrets** (Settings → Secrets and variables → Actions → Secrets):
  - `TEST_SUPABASE_URL` — Dedicated non-production Supabase project URL.
  - `TEST_SUPABASE_KEY` — Dedicated non-production Supabase secret/service key.
  - `TEST_OLLAMA_BASE_URL` *(optional)* — Reachable Ollama URL for full chat roundtrip.
- **`performance.yml` Variables** (Settings → Secrets and variables → Actions → Variables):
  - `OLLAMA_BASE_URL` (default: `http://localhost:11434`)
  - `OLLAMA_MODEL` (default: `qwen2.5-coder:1.5b`)
  - `PERF_AI_MAX_SINGLE_S`, `PERF_AI_MAX_P95_S`, `PERF_AI_MIN_SUCCESS_PCT` *(optional threshold overrides)*

### Self-Hosted Runner Setup for `performance.yml`
1. Provision a Linux host with Docker/Ollama installed (`ollama serve` running on port `11434`).
2. Pull the configured model: `ollama pull qwen2.5-coder:1.5b`.
3. Register a GitHub Actions self-hosted runner in your repository with labels: `self-hosted`, `linux`, `ollama`.

---

## 6. Inspecting Test Reports

- **JUnit XML (`test-reports/*-junit.xml`):** Standard CI format with per-test pass/fail/skip counts and durations.
- **Benchmark & AI Evaluation JSON (`test-reports/*-benchmarks.json`):** Contains:
  - `execution_summary`: total duration, passed, failed, skipped counts.
  - `benchmarks`: avg/min/max/P50/P95/P99 latency (ms), successful/failed counts, success percentage, requests/sec, and `tokens_per_second` (from Ollama's `eval_count` / `eval_duration`).
  - `ai_evaluations`: structured evaluation cases (`case_id`, `prompt`, `context`, `expected_behavior`, `evaluation_criteria`, `actual_response`, `passed`, `evaluation_type`, `notes`).
- In GitHub Actions, open any workflow run and download the uploaded report artifacts (`ci-backend-reports`, `ci-security-reports`, `integration-test-reports`, `performance-benchmark-reports`).

---

## 7. Known Limitations (Due to Read-Only Restriction on Existing Files)

1. **Token metadata in `backend/ollama.py`:** `generate_response()` returns only the assistant text string and discards Ollama's `eval_count` and `eval_duration` fields. Because `backend/` cannot be modified, `tests/performance/test_ai_latency.py`, `test_concurrent_requests.py`, and `test_throughput.py` query Ollama's `/api/chat` directly to collect `tokens_per_second`.
   - *Suggested change if backend edits are later permitted:* Return a typed dataclass/dict from a helper in `backend/ollama.py` containing both `content` and `usage` (`eval_count`, `eval_duration`, `prompt_eval_count`).
2. **API `/health` endpoint scope:** `GET /health` in `backend/main.py` checks API process liveness only—it does not probe Supabase or Ollama. Tests distinguish liveness (`/health`) from dependency readiness (`/model/health`, `/sessions`).
   - *Suggested change:* Add an optional `/ready` endpoint checking both Supabase and Ollama without slowing down `/health`.
3. **No max length on chat message body:** `Chat.message` in `backend/main.py` enforces `min_length=1` but no `max_length`. `tests/security/test_input_validation.py` verifies large inputs do not crash the server (`200`/`413`/`422`).
   - *Suggested change:* Add a reasonable `max_length` (e.g., `16000`) to `Chat.message` and `Edit.content`.
4. **Ollama port in `backend/compose.yaml`:** `ollama` uses `expose: ["11434"]` (internal Docker network only), not `ports: ["11434:11434"]`. Running live AI tests from the host requires Ollama listening on `localhost:11434` (or publishing port `11434` / running pytest inside the Docker network).
5. **Existing `backend/.github/workflows/`:** GitHub Actions only executes workflows located in the repository root `.github/workflows/`. Existing files under `backend/.github/workflows/` were left untouched per file-modification restrictions.
