import argparse
import csv
from pathlib import Path


def generate(path, rows):
    with path.open("x", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(["trip_id", "pickup_community_area", "fare"])
        for index in range(rows):
            cents = (index * 37) % 21_000
            fare = "" if index % 101 == 0 else f"{cents // 100}.{cents % 100:02}"
            writer.writerow([f"{index:032x}", str(index % 77 + 1), fare])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--rows", type=int, default=600_000)
    args = parser.parse_args()
    generate(args.output, args.rows)
