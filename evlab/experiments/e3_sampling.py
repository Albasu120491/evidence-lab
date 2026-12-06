"""Experiment 3: how much checking finds an understated notification.

A notifier leaves out a fraction p of what happened. The receiver picks m time windows at
random and asks for the details. The chance of hitting at least one omitted window is
1 - (1 - p)^m. The simulation is only there to confirm the arithmetic.
"""
import argparse
import math
import os
import random
import sys

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..")))

from evlab.experiments.common import RESULTS_DIR, write_csv  # noqa: E402

P_VALUES = (0.5, 0.3, 0.2, 0.1, 0.05, 0.02, 0.01, 0.005, 0.001)
M_VALUES = (10, 14, 30, 50, 100, 200, 300, 600)


def hit_probability(p, m):
    return 1.0 - (1.0 - p) ** m


def windows_needed(p, confidence):
    return math.ceil(math.log(1.0 - confidence) / math.log(1.0 - p))


def simulate(p, m, trials, seed):
    rng = random.Random(seed)
    hits = 0
    for _ in range(trials):
        if any(rng.random() < p for _ in range(m)):
            hits += 1
    return hits / trials


def run(trials):
    rows = []
    for p in P_VALUES:
        for m in M_VALUES:
            sim = simulate(p, m, trials, seed=int(p * 1e6) * 1000 + m) if (m in (14, 50, 300) and 0.005 < p < 0.5) else ""
            rows.append({"omitted_share": p, "windows_checked": m,
                         "hit_probability": round(hit_probability(p, m), 4),
                         "windows_for_95": windows_needed(p, 0.95), "windows_for_99": windows_needed(p, 0.99),
                         "simulated": round(sim, 4) if sim != "" else ""})
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=20000)
    parser.add_argument("--out", default=os.path.join(RESULTS_DIR, "e3_sampling.csv"))
    args = parser.parse_args()
    rows = run(args.trials)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    write_csv(args.out, rows)
    print("wrote %d rows to %s" % (len(rows), args.out))
    print("| 少报比例 | 抽 14 个窗口 | 抽 30 个 | 抽 100 个 | 95% 把握需要 | 99% 把握需要 |")
    print("|---|---|---|---|---|---|")
    for p in P_VALUES:
        by_m = {r["windows_checked"]: r for r in rows if r["omitted_share"] == p}
        print("| %.1f%% | %.0f%% | %.0f%% | %.0f%% | %d | %d |" % (
            100 * p, 100 * by_m[14]["hit_probability"], 100 * by_m[30]["hit_probability"],
            100 * by_m[100]["hit_probability"], by_m[14]["windows_for_95"], by_m[14]["windows_for_99"]))


if __name__ == "__main__":
    main()
