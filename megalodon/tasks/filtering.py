import csv
import operator
from shutil import copyfileobj

from ..storage import text_output
from .numeric import number

COMPARISONS = {
    "gt": operator.gt,
    "gte": operator.ge,
    "lt": operator.lt,
    "lte": operator.le,
    "num_eq": operator.eq,
}


def conditions(spec, columns):
    raw = spec.get("conditions")
    if not isinstance(raw, list) or not raw:
        raise ValueError("Supply at least one filter condition")
    compiled = []
    for item in raw:
        if not isinstance(item, dict) or item.get("column") not in columns:
            raise ValueError("Choose a column for every condition")
        op, value = item.get("op"), item.get("value")
        if not isinstance(op, str) or not isinstance(value, str):
            raise ValueError("Supply an operator and a text value for every condition")
        numeric = op in COMPARISONS
        if not numeric and op != "eq":
            raise ValueError("Unknown filter operator")
        target = number(value) if numeric else value
        if target is None:
            raise ValueError("Supply a finite number for numeric comparisons")
        compiled.append(
            (columns.index(item["column"]), numeric, COMPARISONS.get(op, operator.eq), target)
        )
    return compiled


def filter_rows(rows, columns, spec, output):
    tests = conditions(spec, columns)
    writer = csv.writer(output)
    excluded = 0
    for row in rows:
        for index, numeric, compare, target in tests:
            value = number(row[index]) if numeric else row[index]
            if value is None or not compare(value, target):
                excluded += 1
                break
        else:
            writer.writerow(row)
    return excluded


def finish(parts, columns, spec, work, destination, settings):
    with text_output(destination, settings) as output:
        csv.writer(output).writerow(columns)
        for part in parts:
            with part.open(encoding="utf-8", newline="") as source:
                copyfileobj(source, output)
            part.unlink()
