import csv
from pathlib import Path

MAX_RECORD_BYTES = 1_000_000
CHUNK_BYTES = 4_000_000
csv.field_size_limit(MAX_RECORD_BYTES)


class CSVError(ValueError):
    pass


def records(source, stop=None):
    """Read whole logical records while keeping even malformed records bounded."""
    first_line = source.tell() == 0

    def lines():
        nonlocal remaining, first_line
        while True:
            data = source.readline(remaining + 1)
            if not data:
                return
            if len(data) > remaining:
                raise CSVError(f"CSV record exceeds {MAX_RECORD_BYTES} bytes")
            remaining -= len(data)
            if first_line:
                data = data.removeprefix(b"\xef\xbb\xbf")
                first_line = False
            yield data.decode("utf-8")

    remaining = MAX_RECORD_BYTES
    reader = csv.reader(lines(), strict=True)
    while stop is None or source.tell() < stop:
        offset = source.tell()
        remaining = MAX_RECORD_BYTES
        try:
            yield next(reader)
        except StopIteration:
            return
        except (UnicodeError, csv.Error, CSVError) as error:
            raise CSVError(f"Invalid CSV at byte {offset}: {error}") from error


def header(path: Path):
    with path.open("rb") as source:
        columns = next(records(source), [])
    if (
        not columns
        or any(not name.strip() for name in columns)
        or len(columns) != len(set(columns))
    ):
        raise CSVError("Supply a CSV with unique, nonempty column headers")
    return columns


def chunks(path, width, chunk_bytes=CHUNK_BYTES):
    with path.open("rb") as source:
        rows = records(source)
        next(rows)
        start = source.tell()
        count = 0
        for row in rows:
            if len(row) != width:
                raise CSVError(f"Expected {width} fields in record ending at byte {source.tell()}")
            count += 1
            if source.tell() - start >= chunk_bytes:
                yield start, source.tell(), count
                start, count = source.tell(), 0
        if count:
            yield start, source.tell(), count
