import csv
from concurrent.futures import ProcessPoolExecutor
from contextlib import ExitStack
from heapq import merge
from operator import itemgetter
from multiprocessing import get_context

from .csvio import chunks, records
from .tasks import aggregate, merge_totals, result_header


def run_chunk(path, bounds, columns, spec, destination):
    start, end, _ = bounds
    with path.open("rb") as source, destination.open("w", newline="", encoding="utf-8") as output:
        source.seek(start)
        return aggregate(records(source, end), columns, spec, output)


def merge_parts(parts, output):
    with ExitStack() as stack:
        readers = [csv.reader(stack.enter_context(p.open(newline="", encoding="utf-8"))) for p in parts]
        merge_totals(merge(*readers, key=itemgetter(0)), csv.writer(output))


def execute(path, columns, spec, work, destination, settings, progress):
    pending = []
    parts = []
    processed = skipped = 0
    with ProcessPoolExecutor(settings.workers, mp_context=get_context("spawn")) as pool:
        def collect():
            nonlocal processed, skipped
            future, count = pending.pop(0)
            skipped += future.result()
            processed += count
            progress(processed, skipped)

        for index, bounds in enumerate(chunks(path, len(columns))):
            part = work / f"{index}.csv"
            parts.append(part)
            pending.append((pool.submit(run_chunk, path, bounds, columns, spec, part), bounds[2]))
            if len(pending) == settings.workers:
                collect()
        while pending:
            collect()
    with destination.open("w", newline="", encoding="utf-8") as output:
        csv.writer(output).writerow(result_header(columns, spec))
        merge_parts(parts, output)
