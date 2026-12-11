import csv
from contextlib import ExitStack
from heapq import merge
from operator import itemgetter

from .workers import Worker
from .csvio import chunks, records
from .storage import text_output
from .tasks import aggregate, merge_totals, result_header


def run_chunk(path, bounds, columns, spec, destination, settings):
    start, end, _ = bounds
    with path.open("rb") as source, text_output(destination, settings) as output:
        source.seek(start)
        return aggregate(records(source, end), columns, spec, output)


def merge_parts(parts, output):
    with ExitStack() as stack:
        readers = [csv.reader(stack.enter_context(p.open(newline="", encoding="utf-8"))) for p in parts]
        merge_totals(merge(*readers, key=itemgetter(0)), csv.writer(output))


MERGE_WIDTH = 16


def reduce_runs(parts, work, settings):
    generation = 0
    while len(parts) > MERGE_WIDTH:
        merged = []
        for offset in range(0, len(parts), MERGE_WIDTH):
            batch = parts[offset:offset + MERGE_WIDTH]
            destination = work / f"merge-{generation}-{offset}.csv"
            with text_output(destination, settings) as output:
                merge_parts(batch, output)
            for path in batch:
                path.unlink()
            merged.append(destination)
        parts = merged
        generation += 1
    return parts


def execute(path, columns, spec, work, destination, settings, progress):
    pending = []
    parts = []
    processed = skipped = 0
    with ExitStack() as stack:
        workers = [Worker() for _ in range(settings.workers)]
        for worker in workers:
            stack.callback(worker.close)

        def collect():
            nonlocal processed, skipped
            finish, count = pending.pop(0)
            skipped += finish()
            processed += count
            progress(processed, skipped)

        for index, bounds in enumerate(chunks(path, len(columns))):
            part = work / f"{index}.csv"
            parts.append(part)
            worker = workers[index % len(workers)]
            finish = worker.start(run_chunk, (path, bounds, columns, spec), part, settings)
            pending.append((finish, bounds[2]))
            if len(pending) == settings.workers:
                collect()
        while pending:
            collect()
    parts = reduce_runs(parts, work, settings)
    with text_output(destination, settings) as output:
        csv.writer(output).writerow(result_header(columns, spec))
        merge_parts(parts, output)
