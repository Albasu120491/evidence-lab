import csv
import hashlib
import os

RESULTS_DIR = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "results"))


def stable_seed(*parts):
    """Same settings, same seed, same numbers: every row of every table can be re-run."""
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:8], 16)


def write_csv(path, rows):
    if not rows:
        raise ValueError("nothing to write")
    keys = list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def mean(values):
    values = list(values)
    return sum(values) / len(values) if values else 0.0


def rates(rows):
    """Aggregate one cell: how wrong the record was, how often the receiver noticed,
    how often the receiver was right overall."""
    return {
        "n": len(rows),
        "inaccuracy": mean(r["inaccuracy"] for r in rows),
        "missing": mean(r["missing"] / r["n_truth"] for r in rows if r["n_truth"]),
        "false": mean(r["false"] / r["n_truth"] for r in rows if r["n_truth"]),
        "blocked": mean(r["blocked"] for r in rows),
        "unfinished": mean(r["unfinished"] for r in rows),
        "noticed": mean(1.0 if r["detected"] else 0.0 for r in rows),
        "correct": mean(1.0 if r["correct"] else 0.0 for r in rows),
    }


def group(rows, key_fields):
    out = {}
    for row in rows:
        out.setdefault(tuple(row[k] for k in key_fields), []).append(row)
    return out
