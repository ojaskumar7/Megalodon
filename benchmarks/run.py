import argparse
import csv
import json
import platform
from decimal import Decimal
from hashlib import file_digest
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from megalodon.config import Settings
from megalodon.csvio import header
from megalodon.engine import execute

from .memory import MemorySampler
from .reference import duckdb_totals, fixture_totals


def run(source, repeats, fixture):
    if not Path("/proc/self/status").exists():
        raise SystemExit("Memory sampling requires Linux procfs")
    if repeats < 1:
        raise SystemExit("Repeat count must be positive")
    columns = header(source)
    spec = {"task": "aggregate", "group": "pickup_community_area", "value": "fare"}
    with source.open("rb") as stream:
        checksum = file_digest(stream, "sha256").hexdigest()
    print(
        json.dumps(
            {
                "input": source.name,
                "bytes": source.stat().st_size,
                "sha256": checksum,
                "python": platform.python_version(),
                "platform": platform.platform(),
                "reference": "SQLite integer cents" if fixture else "DuckDB DECIMAL(38,2)",
            }
        ),
        flush=True,
    )
    with TemporaryDirectory() as tmp:
        expected = fixture_totals(source, Path(tmp)) if fixture else duckdb_totals(source)
    for cycle in range(repeats):
        for workers in (1, 2, 4):
            with TemporaryDirectory() as tmp:
                root = Path(tmp)
                settings = Settings(root, workers=workers)
                result = root / "sum.csv"
                processed = skipped = 0

                def progress(count, excluded):
                    nonlocal processed, skipped
                    processed, skipped = count, excluded

                with MemorySampler() as memory:
                    start = perf_counter()
                    execute(source, columns, spec, root, result, settings, progress)
                    elapsed = perf_counter() - start
                with result.open(newline="") as file:
                    reader = csv.reader(file)
                    next(reader)
                    actual = [(group, Decimal(total)) for group, total in reader]
                if actual != expected:
                    raise RuntimeError(f"Totals differ from reference with {workers} workers")
                print(
                    json.dumps(
                        {
                            "cycle": cycle + 1,
                            "workers": workers,
                            "rows": processed,
                            "skipped": skipped,
                            "seconds": round(elapsed, 3),
                            "rows_per_second": round(processed / elapsed),
                            "peak_coordinator_rss_kib": memory.coordinator_kib,
                            "peak_tree_rss_kib": memory.tree_kib,
                        }
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument(
        "--fixture", action="store_true", help="Check the generated fixture with SQLite"
    )
    args = parser.parse_args()
    run(args.source, args.repeats, args.fixture)
