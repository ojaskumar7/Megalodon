# Megalodon

Megalodon runs parallel batch jobs on CSV data through a dashboard and REST API. Upload a file once and reuse it across jobs. With a trip export, for example, you can total fares by pickup area, extract trips that meet several conditions, or check how many fare values are missing before using the totals in a report.

## Quick start

With Docker and Docker Compose installed, run this from the repository root:

```bash
docker compose up --build -d
```

Open the dashboard at `http://127.0.0.1:8000`. Upload a UTF-8 CSV with unique, nonempty column headers, select a task, and choose **Queue job**.

| Task | Example | Output |
|---|---|---|
| Grouped sum | Sum `fare` by `area` | A CSV with one total per group that has a valid amount. Job metrics report how many rows were skipped. |
| Filter records | Keep trips where `area = Loop` and `fare > 10` | Matching rows with their original columns and order. |
| Column profile | Mark `fare` as an expected numeric column | Blank counts for every column, plus valid and invalid counts, minimum, maximum, and average for numeric columns. |

Select a job in the dashboard to inspect its progress and metrics, preview the first 100 result rows, or download the full CSV. **End session** releases temporary files after jobs using them finish. Saved files can be deleted individually.

Follow service logs with `docker compose logs -f app` and stop the service with `docker compose down`. The `runtime` named volume preserves the catalog and saved files across container recreation.

### Run with Python

On Linux, WSL, or macOS with Python 3.11 or newer, start the same application from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn megalodon.api:app --host 127.0.0.1 --port 8000
```

## Try a job through the API

This four-row example sums fares by area. Run the commands in a second terminal while the service is running. The upload endpoint accepts raw CSV bytes and returns the dataset's `id`.

```bash
curl -fsS 'http://127.0.0.1:8000/api/datasets?name=trips.csv' \
  -H 'Content-Type: text/csv' --data-binary @- <<'CSV'
area,fare
Loop,12.50
North,4.50
Loop,7.50
North,unknown
CSV
```

Replace `DATASET_ID` with the returned `id`. Submission returns HTTP 202 with a new job `id`.

```bash
curl -fsS http://127.0.0.1:8000/api/jobs \
  -H 'Content-Type: application/json' \
  -d '{"dataset_id":"DATASET_ID","spec":{"task":"aggregate","group":"area","value":"fare"}}'
```

Set `job_id` to that job ID and check its status:

```bash
job_id=JOB_ID
curl -fsS "http://127.0.0.1:8000/api/jobs/${job_id}"
```

Once `status` is `completed`, the job reports `processed: 4` and `skipped: 1`. Download the result:

```bash
curl -fsS "http://127.0.0.1:8000/api/jobs/${job_id}/result"
```

```csv
area,sum
Loop,20.00
North,4.50
```

### API reference

| Operation | Endpoint |
|---|---|
| Upload or list datasets | `POST /api/datasets?name=trips.csv` · `GET /api/datasets` |
| Submit or list jobs | `POST /api/jobs` · `GET /api/jobs` |
| Read job status, metrics, or failure reason | `GET /api/jobs/{identifier}` |
| Preview or download a result | `GET /api/jobs/{identifier}/preview` · `GET /api/jobs/{identifier}/result` |
| Delete a dataset or result file | `DELETE /api/datasets/{identifier}` · `DELETE /api/jobs/{identifier}/result` |
| End the current session | `POST /api/session/end` |

Use a dataset ID for dataset routes and a job ID for job routes. The running service exposes interactive API documentation at `/docs`.

## How processing works

FastAPI records the job in SQLite and returns its ID. A scheduler picks the oldest queued job and divides the CSV into chunks at complete record boundaries, so a newline inside a quoted field stays with its record. Worker processes handle chunks in parallel. If a worker crashes, the engine retries its chunk once. Each attempt writes a separate file, and only a successful attempt contributes to the final result. The architecture guide traces a grouped sum through the code and describes restart recovery. [Architecture and repository map](docs/architecture.md)

## Measured performance

On a synthetic CSV with 6 million rows and 77 groups, median aggregation time fell from **12.709 seconds with one worker to 5.198 seconds with four** (2.44×). Each timing covers the engine from chunk scanning through output close. All nine runs matched independently calculated SQLite totals. The benchmark report includes hardware, run-to-run variation, memory measurements, and reproduction commands. [Benchmark report](benchmarks/benchmark.md)

## Configuration

Edit `megalodon.toml` and restart the service to apply changes. Size settings use bytes.

| Setting | Default | Purpose |
|---|---:|---|
| `workers` | 4 | Worker processes available to the active job |
| `storage_directory` | `runtime` | Location of the job catalog, datasets, scratch files, and results |
| `max_upload_bytes` | 5 GB | Maximum size of one uploaded CSV |
| `persistent_file_bytes` | 500 MB | Files up to this size stay available across sessions |
| `disk_budget_bytes` | 20 GB | Combined storage budget for Megalodon |
| `free_reserve_bytes` | 10 GB | Free space to preserve on the storage filesystem |

Compose mounts the configuration read-only. After editing it on the host, run `docker compose up -d --force-recreate`. If you change `storage_directory`, update the volume target in `compose.yaml` to match. On Docker Desktop, the free-space check uses the filesystem in Docker's Linux VM.

## Testing

In the activated Python environment, install the test dependencies and run the suite:

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -v
```

To see retry behavior in isolation, run `python -m unittest -v tests.test_lifecycle.Recovery.test_worker_crash_and_retry`. The test terminates a worker after it writes partial output, verifies the recovered total, and exercises the failure path when both attempts crash.
