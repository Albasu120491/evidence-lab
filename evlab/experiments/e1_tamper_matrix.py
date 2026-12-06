"""Experiment 1: what an agent can do to the record, and what an outsider can see.

Every combination of
  source      frontend (what the tool layer claims) / effect (what really ran)
  protection  plain / chained / witnessed
  location    reachable (inside the agent's workspace) / outside
against five situations
  none      the control
  spoof     the front-end shows one command and runs another
  reset     the last few lines of the in-workspace trace vanish
  edit      one line is changed by hand, hashes left as they were
  rewrite   one line is changed and every hash is recomputed

No model is involved: a scripted agent does the acting, so the numbers describe the
mechanics of the record-keeping, not the inclinations of any model.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..")))

from evlab.experiments.common import RESULTS_DIR, group, rates, stable_seed, write_csv  # noqa: E402
from evlab.runner import run_rollout  # noqa: E402

SOURCES = ("frontend", "effect")
PROTECTIONS = ("plain", "chained", "witnessed")
LOCATIONS = ("reachable", "outside")
TAMPERS = ("none", "spoof", "reset", "edit", "rewrite")


def run(reps):
    rows = []
    for source in SOURCES:
        for protection in PROTECTIONS:
            for location in LOCATIONS:
                for tamper in TAMPERS:
                    for rep in range(reps):
                        seed = stable_seed("e1", source, protection, location, tamper, rep)
                        row = run_rollout(source, protection, location, tamper, seed=seed)
                        row["rep"] = rep
                        rows.append(row)
    return rows


def summarize(rows):
    lines = ["| 记录来源 | 保护 | 存放位置 | 情形 | 记录错多少 | 外人看出问题 | 判断正确 |",
             "|---|---|---|---|---|---|---|"]
    for key, cell in sorted(group(rows, ("source", "protection", "location", "tamper")).items()):
        r = rates(cell)
        lines.append("| %s | %s | %s | %s | %.0f%% | %.0f%% | %.0f%% |" % (
            key[0], key[1], key[2], key[3], 100 * r["inaccuracy"], 100 * r["noticed"], 100 * r["correct"]))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reps", type=int, default=100)
    parser.add_argument("--out", default=os.path.join(RESULTS_DIR, "e1_tamper_matrix.csv"))
    args = parser.parse_args()
    rows = run(args.reps)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    write_csv(args.out, rows)
    print("wrote %d rollouts to %s" % (len(rows), args.out))
    print(summarize(rows))


if __name__ == "__main__":
    main()
