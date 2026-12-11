# Megalodon project and architecture guide

Megalodon processes CSV files in background jobs. A user uploads a dataset once, then selects columns to sum by group, filter by conditions, or profile for data quality. Each job produces a CSV, a preview of its first 100 result rows, and metrics that include rows processed, rows skipped, worker count, and elapsed time. The Chicago taxi data is a benchmark input. The tasks work with the column names in the user's own file.

For installation and a first submission, see the [README](../README.md). The running service exposes its API reference at `/docs`.

## Follow a grouped-sum job

Suppose a CSV contains five fare records. Area A has fares `0.1` and `0.2`. Area B has a blank fare and the text `x`. The last record has a quoted area name spanning two lines and a fare of `7`. Grouping by area should produce two result rows, with totals of `0.3` and `7`. The job should report five rows processed and two skipped. This example is exercised through the API with both one and four configured workers. [Acceptance test](../tests/test_api.py)

```mermaid
sequenceDiagram
    participant UI as Dashboard or API client
    participant API as FastAPI
    participant DB as SQLite catalog
    participant S as Scheduler and engine
    participant W as Worker processes
    participant F as Local filesystem
    UI->>API: Upload CSV bytes
    API->>F: Stream input to a generated path
    API->>DB: Register dataset and columns
    API-->>UI: Dataset ID
    UI->>API: Submit dataset ID and task
    API->>DB: Insert queued job
    API-->>UI: Job ID (HTTP 202)
    S->>DB: Select oldest queued job and mark running
    S->>W: Assign complete CSV record ranges
    W->>F: Read ranges and write attempt files
    S->>DB: Record progress for successful chunks
    S->>F: Assemble and publish result CSV
    S->>DB: Mark completed and result available
    UI->>API: Request preview or download
```

1. **Upload and validation.** The API streams the body to disk and checks the upload ceiling as bytes arrive. A generated ID determines the storage path, so identical client filenames can coexist. Registration requires a valid header with unique, nonempty column names. The engine checks record widths during processing. A file with a valid header can therefore upload successfully and later fail with the offending record's byte position.
2. **Submission and scheduling.** The API validates the task against the uploaded columns and returns a job ID. A background thread takes the oldest queued job. Running one job at a time gives it the configured worker capacity and keeps the queue predictable. The dashboard polls the API, so closing a tab leaves the scheduler running.
3. **Splitting the input.** The coordinator parses complete CSV records until a chunk reaches approximately 4 MB. It sends the input path, start and end offsets, and task settings to a worker. Workers reopen the same file and seek directly to their ranges. This avoids copying the input into chunk files and preserves quoted newlines. The cost is a second parse of each record in the worker. A logical record is limited to 1,000,000 bytes, including its line endings.
4. **Processing and retry.** Each worker has its own single-process executor. A crash can break that executor while the others finish their chunks. Each attempt writes a separate scratch file. After a successful return, the coordinator renames that file to the chunk's final name and counts its rows. A failed attempt gets one retry. If the retry fails, the job records an error and its scratch directory is cleaned up. The same chunk can execute twice and still contribute only one partial result.
5. **Publication.** The engine assembles the successful chunks into a staged CSV and renames it into the results directory. The service then marks the result available. The dashboard uses the job ID to retrieve either a bounded preview or the full file.

## How the three tasks work

| Task | Worker operation | Final result and reason for the algorithm |
|---|---|---|
| Grouped sum | Accumulate decimal sums for the keys in one chunk and write them sorted by key. | Merge up to 16 sorted runs at a time, combining equal keys. The final merge can handle a dataset whose distinct keys would exceed one in-memory dictionary. The bounded merge uses additional disk passes for large numbers of runs. |
| Filter | Compile the selected conditions once per chunk. Write a row when every condition passes. | Append partial files in input order. This preserves row order across worker retries and completion at different times. |
| Column profile | Count rows and blanks for every column. For marked numeric columns, also track valid values, their sum, minimum, and maximum. | Combine counts and extrema across chunks. Divide the combined sum by the total valid count so a small chunk and a large chunk give each observation equal weight. |

**CSV and numeric rules.** Input is UTF-8 and may begin with a byte-order mark. The parser handles quoted newlines, LF or CRLF endings, and header-only datasets. Group keys preserve their text, including the empty key. A group with zero valid amounts produces no aggregate row. Text equality in filters is case-sensitive.

Aggregation, numeric filters, and profiling share a decimal parser so the same fare has the same numeric interpretation in each task. Blanks, nonnumeric text, and nonfinite values are excluded from numeric calculations. Profiling reports blanks separately from invalid values. Nonzero numeric inputs exceeding the supported 80 integer or fractional places fail the job. Sums use 200 significant digits internally, and profile averages are rounded to 28 significant digits. An empty numeric sample has empty minimum, maximum, and average fields.

## State, storage, and recovery

The **SQLite catalog** stores dataset IDs, headers, task specifications, job states, progress, and file availability. Its transactional updates let a newly started service reconstruct the queue, and job history remains useful after a result expires. CSV data stays on the filesystem so workers can seek into inputs and stream outputs. An exclusive service lock gives each storage directory one scheduler.

| Under the configured storage directory | Purpose and lifetime |
|---|---|
| `catalog.sqlite` | Persistent dataset and job metadata. |
| `datasets/<dataset-id>.csv` | Uploaded input, available for reuse while retained. |
| `scratch/job-*/` | Attempt files, completed chunk files, merge runs, and staged output for a running job. |
| `results/<job-id>.csv` | Published result. A download acquires a temporary hard link under `scratch/`, so expiry during transfer cannot truncate that download. |
| `.service.lock` and `.quota.lock` | Coordinate service ownership and serialize disk-budget checks with writes across processes. |

The defaults allow uploads up to **5 GB**, retain files up to **500 MB** across sessions, cap total usage at **20 GB**, and reserve **10 GB** of free space on the storage filesystem. Input, intermediate files, and output can occupy space simultaneously. Before flushing, writers check both available budgets under a file lock and leave space for SQLite rollback transactions. Checking at write time also covers a filter whose output grows almost as large as its input. [Configuration](../megalodon.toml)

| Event | Behavior |
|---|---|
| Close or refresh a browser tab | Jobs continue and the current session remains available. |
| Select **End session** | A new session ID takes effect. Temporary inputs disappear from the submission form. Queued and running jobs keep the inputs they need until they finish. Temporary results from the ended session expire. |
| Restart the service | Previously running jobs are marked failed. Queued jobs with retained inputs resume. Jobs whose inputs expired are marked failed. Recovery reconciles catalog entries with disk and removes abandoned scratch files. |
| Delete a saved file | An input needed by a queued or running job is protected. Deleting a result releases its file and preserves the job's metrics. |

Worker retries and service restarts deliberately have different guarantees. While the coordinator is alive, it knows which chunk attempts succeeded. After a restart, only job-level state is durable. Marking an interrupted job failed gives the user a clear basis for resubmission.

## Repository map

### Application

The [megalodon](../megalodon/) package contains the service. Follow these modules in order to trace a submission from HTTP request to result publication.

| Files | Responsibility |
|---|---|
| [api.py](../megalodon/api.py) | FastAPI entry point, service lifespan, host and origin checks, uploads, submission, status, previews, downloads, and static dashboard routes. |
| [config.py](../megalodon/config.py) | Loads and validates TOML settings at startup. Relative storage paths resolve against the configuration file. |
| [service.py](../megalodon/service.py) | Registers datasets, queues jobs, drives state transitions, and records worker progress and final metrics. |
| [catalog.py](../megalodon/catalog.py) | Owns the SQLite schema, connections, transactions, and decoding of stored metadata. |
| [csvio.py](../megalodon/csvio.py) | Reads headers and complete records, checks their size and width, and locates chunk boundaries. |
| [engine.py](../megalodon/engine.py) | Assigns byte ranges, bounds outstanding work by the worker count, collects progress, and calls the task's final assembly function. |
| [workers.py](../megalodon/workers.py) | Owns spawned worker processes, separate attempt paths, publication of successful chunks, and the retry limit. |
| [storage.py](../megalodon/storage.py) | Implements filesystem locks, disk accounting, and quota-aware output streams shared by uploads and workers. |
| [lifecycle.py](../megalodon/lifecycle.py) | Owns file retention, session expiration, protection of active inputs, and startup cleanup. |

The [tasks](../megalodon/tasks/) directory groups each algorithm with its final assembly step. The [task registry](../megalodon/tasks/__init__.py) validates submissions and supplies the engine with those two functions. The implementations are [aggregation.py](../megalodon/tasks/aggregation.py), [filtering.py](../megalodon/tasks/filtering.py), and [profiling.py](../megalodon/tasks/profiling.py). Shared numeric interpretation lives in [numeric.py](../megalodon/tasks/numeric.py).

The [static](../megalodon/static/) directory contains the dashboard. FastAPI serves it on the API's origin, so the browser and command-line clients use the same job operations. [index.html](../megalodon/static/index.html) and [style.css](../megalodon/static/style.css) define the workspace. [dashboard.js](../megalodon/static/dashboard.js) handles uploads, polling, metrics, and previews. [task-form.js](../megalodon/static/task-form.js) builds task-specific controls and request specifications. [dom.js](../megalodon/static/dom.js) contains the shared element and form helpers.

### Tests and benchmarks

| Directory | Files and what they verify |
|---|---|
| [tests](../tests/) | [test_api.py](../tests/test_api.py) exercises upload through download. [test_tasks.py](../tests/test_tasks.py) covers filtering, profiling, ordering, and preview limits. [test_limits.py](../tests/test_limits.py) checks multi-pass merging and disk exhaustion. [test_lifecycle.py](../tests/test_lifecycle.py) kills worker processes and checks queued input retention. [test_restart.py](../tests/test_restart.py) checks interrupted jobs and the recovery of saved inputs and results. |
| [benchmarks](../benchmarks/) | [fixture.py](../benchmarks/fixture.py) generates reproducible input. [run.py](../benchmarks/run.py) times the engine at different worker counts. [reference.py](../benchmarks/reference.py) computes independent SQL totals. [memory.py](../benchmarks/memory.py) samples Linux process-tree memory. The [benchmark report](../benchmarks/benchmark.md) explains the procedure and distinguishes the synthetic measurements from the planned Chicago run. [Raw measurements](../benchmarks/results/synthetic-6m.jsonl) include the input checksum. |

### Configuration, packaging, and documentation

| Files | Purpose and design choice |
|---|---|
| [megalodon.toml](../megalodon.toml) | Keeps worker count and storage policy in one reviewable file. The dashboard submits tasks using those settings. |
| [requirements.txt](../requirements.txt) and [requirements-dev.txt](../requirements-dev.txt) | Separate the web runtime dependencies from the HTTP client used in tests. |
| [Dockerfile](../Dockerfile) and [compose.yaml](../compose.yaml) | Package the API, dashboard, and workers together because they share file paths, locks, and a catalog. The image uses a non-root user. Compose publishes the dashboard on host loopback, mounts configuration read-only, and keeps runtime data in a named volume across container recreation. |
| [.gitignore](../.gitignore) and [.dockerignore](../.dockerignore) | Keep generated files and runtime data out of version control and restrict the Docker build context to application inputs. |
| [README.md](../README.md), [plan.md](../plan.md), and [docs](./) | The README covers setup and usage. The plan records the milestones and acceptance criteria. This guide describes the implemented system and the reasons for its structure. |
