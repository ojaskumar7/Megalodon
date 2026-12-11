# Megladon

Megladon runs CSV processing jobs through a dashboard and REST API. Upload a dataset, choose grouped aggregation, filtering, or profiling, and preview or download the resulting CSV.

## Run with Docker

From the repository root, start the dashboard, API, and processing workers with Docker Compose:

```bash
docker compose up --build -d
```

Open `http://127.0.0.1:8000`. Use `docker compose logs -f app` to follow the service and `docker compose down` to stop it. Compose keeps the catalog and saved files in the `runtime` named volume across container recreation. Temporary files follow the usual session cleanup rules.

Compose mounts `megladon.toml` read-only. After editing the file on the host, run `docker compose up -d --force-recreate` to apply it. If you change `storage_directory`, update the volume target in `compose.yaml` to match the new container path.

Megladon checks the free space reported by the volume's filesystem. On Docker Desktop, that figure comes from Docker's Linux VM.

## Run locally

From the repository root, on Linux, WSL, or macOS with Python 3.11 or newer:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn megladon.api:app --host 127.0.0.1 --port 8000
```

Open the dashboard at `http://127.0.0.1:8000`. Interactive API documentation is available at `/docs`.

## Submit a job

Upload a UTF-8 CSV with unique, nonempty column headers. Choose the dataset and a task, then select **Queue job**.

| Task | How it works |
|---|---|
| Grouped sum | Choose a group column and an amount column. The job sums valid amounts per group and counts skipped rows. |
| Filter records | Add text or numeric conditions. The result contains rows matching every condition, in their original order. |
| Column profile | Mark the expected numeric columns. Inspect blanks across all columns and numeric validity, ranges, and averages for marked columns. |

Select a job in the history to inspect its metrics, preview up to 100 rows, and download the full CSV. **End session** releases temporary files once queued and running jobs finish using them. Saved files can be deleted individually.

The upload API accepts raw CSV bytes. For example:

```bash
curl --data-binary @trips.csv -H 'Content-Type: text/csv' \
  'http://127.0.0.1:8000/api/datasets?name=trips.csv'
```

Use the returned dataset ID and column names when submitting a task:

```bash
curl -H 'Content-Type: application/json' \
  -d '{"dataset_id":"DATASET_ID","spec":{"task":"aggregate","group":"area","value":"fare"}}' \
  http://127.0.0.1:8000/api/jobs
```

## Configuration

Edit `megladon.toml` and restart the service to apply changes. It controls the worker count, storage directory, upload ceiling, file retention threshold, total disk budget, and free-space reserve. Size settings use bytes. The default storage directory is `runtime/`.

## Development

```bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -v
```

The processing algorithms, scheduler, storage management, API, and dashboard are described in the [implementation notes](docs/architecture.md). The [benchmark guide](benchmarks/benchmark.md) includes reproduction commands and measured results.
