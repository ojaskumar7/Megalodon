import csv
from decimal import Decimal, InvalidOperation, localcontext
from itertools import groupby
from operator import itemgetter


def number(text):
    try:
        value = Decimal(text.strip())
    except InvalidOperation:
        return None
    if not value.is_finite():
        return None
    if value.is_zero():
        return Decimal(0)
    if value.adjusted() >= 80 or value.as_tuple().exponent < -80:
        raise ValueError("Numeric input exceeds 80 integer or fractional places")
    return value


def validate(spec, columns):
    if spec.get("task") != "aggregate":
        raise ValueError("Unknown task")
    for key in ("group", "value"):
        if spec.get(key) not in columns:
            raise ValueError(f"Choose a valid {key} column")
    return spec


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


def result_header(columns, spec):
    group = spec["group"]
    return [group, "sum" if group != "sum" else "sum_value"]
