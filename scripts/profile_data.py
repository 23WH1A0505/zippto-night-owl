from __future__ import annotations

import csv
from collections import Counter, defaultdict
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"


def rows(filename: str):
    with (RAW / filename).open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def main() -> None:
    orders = list(rows("orders.csv"))
    print("order_rows", len(orders))
    print("status", Counter(row["status"] for row in orders))
    print("source_system", Counter(row["source_system"] for row in orders))
    print("test", Counter(row["is_test"] for row in orders))
    print("timestamps ending Z", sum(row["created_at"].endswith("Z") for row in orders))
    print("timestamps without Z", sum(not row["created_at"].endswith("Z") for row in orders))
    print("city", Counter(row["city"] for row in orders))
    print("duplicate order_id", sum(count - 1 for count in Counter(r["order_id"] for r in orders).values()))
    print("duplicate IDs (most repeated)", Counter(r["order_id"] for r in orders).most_common(10))

    by_id = defaultdict(list)
    for row in orders:
        by_id[row["order_id"]].append(row)
    duplicate_groups = [group for group in by_id.values() if len(group) > 1]
    print("duplicate groups with conflicting records", sum(len({tuple(sorted(r.items())) for r in g}) > 1 for g in duplicate_groups))
    print("duplicate status combinations", Counter(tuple(sorted(r["status"] for r in g)) for g in duplicate_groups))
    print("duplicate test combinations", Counter(tuple(sorted(r["is_test"] for r in g)) for g in duplicate_groups))
    print("duplicate examples", duplicate_groups[:2])
    print("refund examples", [r for r in orders if r["status"] == "REFUNDED"][:3])

    time_by_source = defaultdict(Counter)
    sample_by_source = {}
    for row in orders:
        time_by_source[row["source_system"]]["Z" if row["created_at"].endswith("Z") else "no Z"] += 1
        sample_by_source.setdefault(row["source_system"], row["created_at"])
    print("timestamp style by source", dict(time_by_source))
    print("timestamp samples by source", sample_by_source)

    for filename in ("experiment_assignment.csv", "customers.csv", "stores.csv"):
        data = list(rows(filename))
        print(filename, "rows", len(data), "sample", data[:3])
        if filename == "experiment_assignment.csv":
            print("groups", Counter(row["experiment_group"] for row in data))
        elif filename == "customers.csv":
            print("customer city", Counter(row["city"] for row in data))
        elif filename == "stores.csv":
            print("store city / enabled", Counter((row["city"], row["night_enabled"]) for row in data))


if __name__ == "__main__":
    main()
