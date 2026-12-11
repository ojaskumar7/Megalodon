import csv
from contextlib import ExitStack
from decimal import Decimal, localcontext
from heapq import merge
from itertools import groupby
from operator import itemgetter

from ..storage import text_output
from .numeric import number


def aggregate(rows, columns, spec, output):
    group = columns.index(spec["group"])
    amount = columns.index(spec["value"])
    totals = {}
    skipped = 0
    with localcontext(prec=200):
        for row in rows:
            value = number(row[amount])
            if value is None:
                skipped += 1
            else:
                key = row[group]
                totals[key] = totals.get(key, 0) + value
    csv.writer(output).writerows((k, format(totals[k], "f")) for k in sorted(totals))
    return skipped


def merge_totals(sorted_rows, writer):
    with localcontext(prec=200):
        for key, group in groupby(sorted_rows, key=itemgetter(0)):
            total = sum(Decimal(row[1]) for row in group)
            writer.writerow([key, format(total, "f")])


def merge_parts(parts, output):
    with ExitStack() as stack:
        readers = [
            csv.reader(stack.enter_context(p.open(newline="", encoding="utf-8"))) for p in parts
        ]
        merge_totals(merge(*readers, key=itemgetter(0)), csv.writer(output))


MERGE_WIDTH = 16


def reduce_runs(parts, work, settings):
    generation = 0
    while len(parts) > MERGE_WIDTH:
        merged = []
        for offset in range(0, len(parts), MERGE_WIDTH):
            batch = parts[offset : offset + MERGE_WIDTH]
            destination = work / f"merge-{generation}-{offset}.csv"
            with text_output(destination, settings) as output:
                merge_parts(batch, output)
            for path in batch:
                path.unlink()
            merged.append(destination)
        parts = merged
        generation += 1
    return parts


def finish(parts, columns, spec, work, destination, settings):
    parts = reduce_runs(parts, work, settings)
    group = spec["group"]
    with text_output(destination, settings) as output:
        csv.writer(output).writerow([group, "sum" if group != "sum" else "sum_value"])
        merge_parts(parts, output)
