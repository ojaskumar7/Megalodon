# Aggregation benchmark

The benchmark groups taxi fares by pickup community area. The timer includes CSV boundary scanning, worker startup, processing, merge, and output close. Upload, HTTP handling, fixture generation, and reference queries are excluded from the timing. The program reports elapsed seconds, rows per second, excluded rows, and sampled peak resident memory for the coordinator and its process tree. It checks every group and sum before reporting a successful run.

## Chicago Taxi Trips

Use Linux or WSL for the process memory sampler. From the repository root, activate the project environment, install DuckDB for verification, and export a fixed month with a stable sort order:

```bash
python -m pip install duckdb
curl --fail --show-error --get 'https://data.cityofchicago.org/resource/wrvz-psew.csv' \
  --data-urlencode '$select=trip_id,pickup_community_area,fare' \
  --data-urlencode "\$where=trip_start_timestamp >= '2023-01-01T00:00:00' AND trip_start_timestamp < '2023-02-01T00:00:00'" \
  --data-urlencode '$order=trip_id' \
  --data-urlencode '$limit=1000000' \
  --output /tmp/chicago-taxi-2023-01.csv
python -m benchmarks.run /tmp/chicago-taxi-2023-01.csv --repeats 3
```

Keep the downloaded snapshot with the SHA-256 printed by the runner. The city can revise its historical data. The reference query reads columns as text and computes the Chicago fare totals with DuckDB decimal arithmetic. This reference assumes currency values with at most two decimal places. Use successively larger exports to investigate the 5 GB target. Record any enforced memory limit alongside the results. [Chicago Taxi Trips, 2013–2023](https://data.cityofchicago.org/Transportation/Taxi-Trips-2013-2023-/wrvz-psew)

The public endpoint could not be resolved in the implementation environment. A Chicago snapshot, DuckDB comparison, and memory-limited 5 GB measurement remain pending.

## Measured synthetic fixture

The deterministic fixture contains 6,000,000 rows, 77 groups, and 59,406 blank fares. It occupies 259,830,414 bytes. The verifier stores fares as integer cents in SQLite and independently computes every group total. The three runs at each worker count all passed.

```bash
python -m benchmarks.fixture /tmp/megalodon-6m.csv --rows 6000000
python -m benchmarks.run /tmp/megalodon-6m.csv --fixture --repeats 3
```

| Workers | Median elapsed | Elapsed range | Median rows/s | Highest sampled process-tree RSS |
|---:|---:|---:|---:|---:|
| 1 | 12.709 s | 12.620–12.734 s | 472,118 | 60.8 MiB |
| 2 | 6.651 s | 6.557–6.658 s | 902,114 | 83.4 MiB |
| 4 | 5.198 s | 5.196–5.205 s | 1,154,214 | 128.9 MiB |

Runs used an Intel Core i7-13620H, WSL2 Linux 6.6.87.2, Python 3.12.3, 4 MB target input chunks, and a warm filesystem cache. The median four-worker speedup was 2.44× on this fixture. The coordinator peaked at 25.8 MiB. The sampler reads Linux procfs every 50 ms. Summed RSS counts shared pages in each process and can miss short peaks. These runs used the host's available memory without an imposed 1 GB limit. [Raw measurements and checksum](results/synthetic-6m.jsonl)

## Worker failure demonstration

```bash
python -m unittest -v tests.test_lifecycle.Recovery.test_worker_crash_and_retry
```

The test exits an actual worker after creating a partial result. The scheduler retries that chunk, and the check compares the published rows with the expected total. A second case crashes both attempts and checks the failed job state and cleanup.
