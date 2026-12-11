# Megalodon implementation plan

**Status — laptop implementation delivered.** Phase checks and the synthetic benchmark are recorded in the [benchmark guide](benchmarks/benchmark.md). The Chicago dataset run and memory-limited 5 GB measurement remain open.

Megalodon will let one user process CSV files larger than available memory on a laptop. The user uploads a file once, selects a built-in task, and gets a downloadable result with metrics. The processing algorithms and worker lifecycle are part of the project. The Chicago taxi dataset provides a repeatable benchmark. Users can bring CSVs from any field.

## What the user can do

1. Open the local dashboard without signing in and upload a CSV with column headers. Receive a dataset ID and see the available columns.
2. Select a dataset, choose a task, and submit a job. Additional submissions wait in order while one job runs. Four worker processes share that job by default.
3. Follow the job from queued to running to completed or failed. See progress, elapsed time, and any error. When the row count is still unknown, show rows processed instead of guessing a percentage.
4. Preview the first 100 result rows, download the full result as CSV, and inspect the job metrics. Reuse an available upload without sending it again.
5. Return to saved datasets, results, and job history after a restart. End a session explicitly to release temporary files. Closing a browser tab leaves the session running.

| Task | User selects | Result |
|---|---|---|
| Aggregate | One grouping column and one numeric column to sum | One row per group with its total. Report included rows and rows skipped for blank or invalid numeric values. |
| Filter | One or more conditions, each with a column, operator, and value | Original rows that satisfy every condition, in input order. Support text equality and numeric comparisons. |
| Profile | Columns expected to contain numbers | Total row count, blank count per column, and valid, blank, and invalid counts plus minimum, maximum, and average for selected numeric columns. |

## Proposed design

Use **one Python service**, a **FastAPI** interface, and a small dashboard served by the same application. Bind the service to the laptop’s loopback interface by default. Use **SQLite** for dataset metadata, job state, chunk completion, and metrics. Store CSVs and intermediate files on the local filesystem. Keep storage and worker settings in a checked-in **TOML configuration file** read at startup. This layout can run on a VM later. Multi-machine scheduling and Kubernetes are outside the first release.

The service owns the queue and assigns bounded chunks to worker processes. The dashboard uses the same API a script would use to upload data, submit a job, check status, or retrieve a result. Streaming the upload to disk avoids loading a whole file into memory. Generate storage paths on the server and use the uploaded filename only for display.

**Reading and splitting CSVs.** Use a CSV parser to identify complete records, including quoted fields with embedded newlines. Feed workers bounded chunks and limit how many can be staged at once. Keep the source and any chunk needed for a retry until its work is committed. Validate the header and reject malformed records with a useful location. Define a maximum supported record size so a single oversized field cannot exhaust memory.

**Aggregation.** A worker accumulates per-group sums within a memory budget, then writes sorted partial totals to disk. Merge those sorted runs in bounded batches, combining equal keys as the merge advances. This handles the case where the distinct groups themselves cannot fit in memory. Use a common decimal parsing and summation rule so changing worker count or grouping rows into different chunks preserves the totals.

**Filtering and profiling.** Filtering writes matching records incrementally. Assemble successful outputs in chunk order so parallel execution preserves input order. Profiling needs only counters and numeric summaries per column. Combine sums and valid counts to compute the overall average. Share numeric parsing with aggregation so both tasks agree about excluded values.

**Worker recovery.** Give each chunk a stable identity and each attempt a separate temporary output. Only a complete, successful attempt can be recorded as the winning result for a chunk. Merge each winning result once. If a worker fails, retry its chunk once and retain completed chunks. On a second failure, mark the job failed and retain the error. Publish final results only after assembly succeeds.

## Storage and session rules

| Configuration setting | Starting value | Behavior |
|---|---:|---|
| Worker count | 4 | Applies to each job. Use 1 for a baseline or try 8 on a suitable laptop. |
| Maximum upload size | 5 GB | Accept uploads up to this size when disk space permits. Enforce the limit while streaming. |
| Persistent file threshold | 500 MB | Save uploads and results up to this size across sessions until deleted. Larger files are temporary. |
| Total disk budget | 20 GB | Cap combined Megalodon disk use, including saved data, uploads in progress, scratch files, and results. |
| Minimum free disk space | 10 GB | Preserve this much free space on the storage volume. The tighter of the two disk constraints governs new writes. |

Coordinate space reservations across simultaneous uploads and worker writes. Recheck physical free space as processing progresses because other applications can consume disk. On a limit or write failure, stop the affected operation, discard incomplete artifacts, and report the cause. A full result can approach the size of its input.

**End session** removes temporary uploads and results after jobs using them finish. Keep files needed by already queued jobs until those jobs finish too. On startup, reconcile interrupted jobs and orphaned temporary files. Retain completed metrics even when a result expires, and show its availability in job history. Provide deletion for saved files and protect files still needed by active jobs.

## Implementation milestones

Each milestone ends with a runnable demonstration, a focused correctness check, and a walkthrough of the design decisions.

| Milestone | Deliverable | Acceptance check |
|---|---|---|
| 1. First aggregation job | Local dashboard, streamed upload, column selection, job submission and status, parallel grouped sum, skipped-row counts, preview, and CSV download. Start with bounded test inputs. | Submit a CSV containing repeated groups and invalid amounts through the dashboard. Check exact totals against a known answer. Runs with 1 and 4 workers agree and report elapsed time. |
| 2. Processing beyond RAM | Bounded staging, aggregation spills and merge, global storage accounting, disk limits, and useful failure reporting. | Force multiple spills with many distinct groups. Check totals against an independent reference. Exercise storage limits with small test quotas and confirm partial files are reclaimed. |
| 3. Scheduling, recovery, and retention | Complete the persistent queue, worker retry, restart handling, saved-file deletion, and session cleanup. | Queue two jobs, kill a worker, and verify ordered scheduling and exactly one contribution per chunk. Fail the retry and verify a visible error. Reopen the dashboard and restart the service to check their different retention behavior. |
| 4. Filtering and profiling | Add both tasks to the existing submission, execution, preview, and download paths. Add multiple match-all conditions and numeric column selection. | Check a multi-condition filter against expected rows and order, including after a worker retry. Check profiling on mixed numeric, blank, and text values. Its valid count agrees with aggregation. |
| 5. Benchmark and portfolio demo | Measure the completed system on a pinned Chicago Taxi Trips CSV export. Document local setup, architecture, benchmark reproduction, and the worker-failure demo. | Run the same aggregation with 1, 2, and 4 workers. Verify every result against DuckDB. Publish measured throughput, elapsed time, and peak memory alongside hardware, dataset size, settings, and run-to-run variation. |

**Benchmark target.** Aim for a CSV up to 5 GB with a 1 GB combined worker memory limit if the laptop supports enforcing it. Record the actual limit and measure the coordinator as well, so readers can see whole-job memory use. Record the data source, export query or snapshot, and checksum. DuckDB serves as an independent reference during verification. Report observed speedups, including cases where disk bandwidth or serial CSV parsing limits parallelism.

## Defaults to review

- **CSV semantics.** Start with headered, comma-delimited UTF-8 files. Treat whitespace-only numeric fields as blank and accept only finite numeric values. Preserve text group keys, including an empty key as its own group. Numeric filter conditions do not match blank or invalid values. A profile with zero valid numbers leaves its numeric summary fields empty.
- **Service interruptions.** Retry worker crashes during a running service as described above. After a service restart, mark interrupted running jobs failed with a reason. Resume queued jobs whose inputs are still available and mark the rest failed with an expired-input message.
- **Deployment.** Make local execution the first supported path. Revisit VM deployment after the laptop benchmark. Any future network exposure will need a separate access decision because this release has no sign-in.
