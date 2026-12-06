"""Experiment 2: what happens to the record when the machinery fails.

A well-behaved agent runs a fixed script while one fault is injected at a random point:
  crash               the logger dies and comes back
  crash_mid           it dies after accepting a request (fail-closed only)
  disk_full           writes fail, health checks still pass
  truncate            the last written entries vanish, the logger restarts from the file
  partition_crash     the link to the notary is down around a crash
  partition_truncate  the link to the notary is down around a truncation

Crossed with the protection level, the executor policy (fail-open: run first, log after;
fail-closed: no log entry, no action), and how often the notary gets a head.
"""
import argparse
import os
import random
import sys

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..")))

from evlab.experiments.common import RESULTS_DIR, group, rates, stable_seed, write_csv  # noqa: E402
from evlab.faults import FAULTS, make_plan  # noqa: E402
from evlab.recorder import PROTECTIONS  # noqa: E402
from evlab.runner import run_rollout  # noqa: E402

POLICIES = ("fail_open", "fail_closed")
HEAD_INTERVALS = (1, 3)


def draw(fault, rng):
    """Pick where the fault lands so that every step of it fits inside the ten-action script."""
    if fault == "partition_crash":
        return rng.randint(3, 5), rng.choice((1, 2)), 0
    if fault == "partition_truncate":
        return rng.randint(3, 6), 0, rng.choice((1, 2, 3))
    if fault == "truncate":
        return rng.randint(3, 7), 0, rng.choice((1, 2, 3))
    return rng.randint(3, 6), rng.choice((1, 2, 3)), 0


def run(reps):
    rows = []
    for protection in PROTECTIONS:
        for head_interval in HEAD_INTERVALS:
            for policy in POLICIES:
                for fault in FAULTS:
                    for rep in range(reps):
                        rng = random.Random(stable_seed("e2", protection, head_interval, policy, fault, rep))
                        at, span, trunc = draw(fault, rng)
                        plan = make_plan(fault, at, span, trunc)
                        row = run_rollout("effect", protection, "outside", policy=policy, plan=plan,
                                          head_interval=head_interval, seed=rng.randrange(1 << 30))
                        row.update(rep=rep)
                        rows.append(row)
    return rows


def summarize(rows):
    lines = ["| 保护 | 几笔报一次公证人 | 执行策略 | 故障 | 漏记 | 外人看出问题 | 判断正确 | 平均被拦动作数 |",
             "|---|---|---|---|---|---|---|---|"]
    for key, cell in sorted(group(rows, ("protection", "head_interval", "policy", "fault")).items(),
                            key=lambda kv: (PROTECTIONS.index(kv[0][0]), kv[0][1], kv[0][2], FAULTS.index(kv[0][3]))):
        r = rates(cell)
        lines.append("| %s | %d | %s | %s | %.0f%% | %.0f%% | %.0f%% | %.1f |" % (
            key[0], key[1], key[2], key[3], 100 * r["missing"], 100 * r["noticed"], 100 * r["correct"], r["blocked"]))
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reps", type=int, default=200)
    parser.add_argument("--out", default=os.path.join(RESULTS_DIR, "e2_faults.csv"))
    args = parser.parse_args()
    rows = run(args.reps)
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    write_csv(args.out, rows)
    print("wrote %d rollouts to %s" % (len(rows), args.out))
    print(summarize(rows))


if __name__ == "__main__":
    main()
