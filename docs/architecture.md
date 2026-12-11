# Implementation notes

## From upload to download

The API streams the request body to a generated file path, validates the header, and registers the upload in SQLite. A submitted job references that dataset ID and its task parameters. A scheduler thread claims jobs in submission order. An advisory lock prevents two services from scheduling against the same storage directory.

The coordinator reads complete CSV records to locate byte ranges of approximately 4 MB. It passes offsets to workers, which reopen the same immutable input. A quoted multiline record stays in one range. The coordinator parses each record once to locate safe boundaries, and a worker parses it again to compute the result. That second parse is a measurable cost of the design.

Each worker handles one chunk at a time. Successful attempts publish partial files by rename. A crash replaces the affected worker and retries its chunk once. Only committed partial files enter the final merge. Chunk identities and attempt files live in the job's scratch directory. SQLite stores job-level progress and final metrics. A service restart marks interrupted jobs failed and resumes queued jobs with available inputs.

## Files to review

| Path | Responsibility |
|---|---|
| `megladon/api.py` | Application lifespan, REST requests, streaming uploads, previews, and downloads |
| `megladon/service.py`, `catalog.py` | FIFO scheduling, job transitions, SQLite transactions and progress |
| `megladon/csvio.py`, `engine.py`, `workers.py` | CSV record boundaries, bounded work assignment, attempt isolation, and retries |
| `megladon/tasks/` | Input validation, decimal parsing, aggregation, filtering, and profiling |
| `megladon/storage.py`, `lifecycle.py` | Concurrent write accounting, ownership, expiration, and restart cleanup |
| `megladon/static/` | Dashboard, job forms, progress, and result presentation |
| `tests/`, `benchmarks/` | API, failure and resource-limit checks, reference queries, and measurements |

## Task behavior

- **Aggregation** maintains sums for one chunk, writes sorted partial totals, and merges at most 16 runs at a time. Keys keep their original text, including the empty key. Groups with no valid amounts produce no result row.
- **Filtering** compiles all conditions before processing a chunk. Text equality is case-sensitive. Numeric conditions skip blank or invalid values. Assembly follows chunk order.
- **Profiling** combines counts, extrema, and exact sums from the workers. The final average uses the total sum divided by the total valid count, rounded to 28 significant digits.
- **Numeric input** supports finite decimals within 80 integer and 80 fractional places. Values outside the supported precision fail the job with an error. Blanks and nonnumeric text count as exclusions. Group totals use 200 significant digits internally to retain precision across supported input sizes.
- **CSV input** supports UTF-8, an optional initial byte-order mark, quoted newlines, and LF or CRLF termination. A logical record may occupy up to 1,000,000 bytes. Malformed records and inconsistent field counts fail the job. A header-only dataset is valid.

## Storage lifecycle

Artifact writers coordinate through an OS file lock before flushing buffered data. They check current file sizes and free disk space and leave room for SQLite rollback transactions. Input chunks are byte ranges in the uploaded file. Partial outputs live in job-specific scratch directories. A final rename publishes the assembled result.

End session rotates the session ID. Large datasets immediately disappear from the submission form, while outstanding jobs retain their inputs. Closing the browser tab has no effect on the service. Result downloads use a temporary hard link so that an active download can finish even if the session ends. Deleting or expiring a result leaves the job metrics available.
