import csv
import sqlite3
from decimal import Decimal


def duckdb_totals(source):
    import duckdb

    with duckdb.connect() as db:
        groups = db.execute(
            """
            SELECT coalesce(pickup_community_area, ''), sum(try_cast(fare AS DECIMAL(38,2)))
            FROM read_csv(?, header=true, all_varchar=true)
            WHERE try_cast(fare AS DECIMAL(38,2)) IS NOT NULL
            GROUP BY 1 ORDER BY 1
        """,
            [str(source)],
        ).fetchall()
    return groups


def fixture_totals(source, directory):
    # The fixture only emits blank or exact two-place fares.
    with sqlite3.connect(directory / "reference.sqlite") as db, source.open(newline="") as file:
        db.execute("CREATE TABLE trips(area TEXT, cents INTEGER)")
        rows = csv.DictReader(file)
        db.executemany(
            "INSERT INTO trips VALUES(?,?)",
            (
                (row["pickup_community_area"], int(row["fare"].replace(".", "")))
                for row in rows
                if row["fare"]
            ),
        )
        return [
            (area, Decimal(total) / 100)
            for area, total in db.execute(
                "SELECT area,SUM(cents) FROM trips GROUP BY area ORDER BY area"
            )
        ]
