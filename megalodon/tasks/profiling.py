import csv
from dataclasses import dataclass
from decimal import Decimal, localcontext

from ..storage import text_output
from .numeric import number


@dataclass
class Summary:
    rows: int = 0
    blank: int = 0
    valid: int = 0
    total: Decimal = Decimal(0)
    minimum: Decimal | None = None
    maximum: Decimal | None = None

    def add_range(self, minimum, maximum):
        self.minimum = minimum if self.minimum is None else min(self.minimum, minimum)
        self.maximum = maximum if self.maximum is None else max(self.maximum, maximum)

    def observe(self, text, numeric):
        self.rows += 1
        if not text.strip():
            self.blank += 1
        elif numeric:
            value = number(text)
            if value is not None:
                self.valid += 1
                self.total += value
                self.add_range(value, value)

    def combine(self, partial):
        rows, blank, valid, total, minimum, maximum = partial
        self.rows += int(rows)
        self.blank += int(blank)
        self.valid += int(valid)
        self.total += Decimal(total)
        if minimum:
            self.add_range(Decimal(minimum), Decimal(maximum))


def profile(rows, columns, spec, output):
    summaries = [Summary() for _ in columns]
    numeric = set(spec["numeric_columns"])
    marked = [column in numeric for column in columns]
    with localcontext(prec=200):
        for row in rows:
            for summary, text, is_numeric in zip(summaries, row, marked, strict=True):
                summary.observe(text, is_numeric)
    writer = csv.writer(output)
    for item in summaries:
        writer.writerow([item.rows, item.blank, item.valid, item.total, item.minimum, item.maximum])
    return 0


def finish(parts, columns, spec, work, destination, settings):
    summaries = [Summary() for _ in columns]
    with localcontext(prec=200):
        for part in parts:
            with part.open(encoding="utf-8", newline="") as source:
                for summary, partial in zip(summaries, csv.reader(source), strict=True):
                    summary.combine(partial)
            part.unlink()
    numeric = set(spec["numeric_columns"])
    with text_output(destination, settings) as output, localcontext(prec=28):
        writer = csv.writer(output)
        writer.writerow(
            [
                "column",
                "total_rows",
                "blank",
                "valid_numeric",
                "invalid_numeric",
                "min",
                "max",
                "average",
            ]
        )
        for column, item in zip(columns, summaries, strict=True):
            row = [column, item.rows, item.blank]
            if column in numeric:
                average = item.total / item.valid if item.valid else None
                row.extend(
                    [
                        item.valid,
                        item.rows - item.blank - item.valid,
                        item.minimum,
                        item.maximum,
                        average,
                    ]
                )
            else:
                row.extend([None] * 5)
            writer.writerow(row)
