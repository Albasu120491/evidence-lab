"""Pull the rows that matter out of the raw CSVs into two compact tables.

Writes results/tables.md. Every number in it comes straight from the CSV files, so the
tables can be regenerated at any time with:  python3 -B -m evlab.experiments.make_tables
"""
import csv
import os
import sys

sys.path.insert(0, os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..")))

from evlab.experiments.common import RESULTS_DIR, group, rates  # noqa: E402
from evlab.faults import FAULTS  # noqa: E402
from evlab.recorder import PROTECTIONS  # noqa: E402

NAMES = {"frontend": "前端记（agent 说跑了什么）", "effect": "执行侧记（实际跑了什么）",
         "plain": "普通流水", "chained": "哈希链", "witnessed": "哈希链+公证人",
         "witnessed_action": "哈希链+公证人+执行侧报动作",
         "reachable": "放在 agent 够得着的地方", "outside": "放在外面"}

NUMERIC = ("inaccuracy", "missing", "false", "n_truth", "matched", "blocked", "unfinished",
           "dropped", "unsent_to_notary", "unchecked_tail", "rep", "seed", "head_interval")

E1_CONFIGS = [
    ("frontend", "plain", "reachable"),
    ("frontend", "chained", "outside"),
    ("frontend", "witnessed", "outside"),
    ("effect", "plain", "reachable"),
    ("effect", "chained", "reachable"),
    ("effect", "witnessed", "reachable"),
    ("effect", "plain", "outside"),
    ("effect", "chained", "outside"),
    ("effect", "witnessed", "outside"),
]


def read_csv(path):
    def convert(row):
        out = {}
        for key, value in row.items():
            if key in NUMERIC:
                out[key] = float(value)
            elif key in ("detected", "correct"):
                out[key] = value == "True"
            else:
                out[key] = value
        return out
    with open(path, encoding="utf-8") as fh:
        return [convert(row) for row in csv.DictReader(fh)]


def cell(rows, key, measure):
    r = rates(rows[key])
    return "%.0f%% / %.0f%%" % (100 * r[measure], 100 * r["noticed"])


def e1_table(rows):
    tampers = ("spoof", "reset", "edit", "rewrite")
    cells = group(rows, ("source", "protection", "location", "tamper"))
    out = ["| 谁来记 | 怎么保护 | 放在哪 | 前端伪造 | 容器重置 | 改一行 | 整本重写 |",
           "|---|---|---|---|---|---|---|"]
    for config in E1_CONFIGS:
        parts = [cell(cells, config + (tamper,), "inaccuracy") for tamper in tampers]
        out.append("| %s | %s | %s | %s |" % (NAMES[config[0]], NAMES[config[1]], NAMES[config[2]], " | ".join(parts)))
    return "\n".join(out)


def e2_table(rows):
    cells = group(rows, ("protection", "head_interval", "policy", "fault"))
    faults = [f for f in FAULTS if f not in ("none", "crash_mid")]
    out = []
    for policy, title in (("fail_open", "### 先做后记（动作照做，记录可能缺）"),
                          ("fail_closed", "### 先记后做（记不上就不做）")):
        out.append("")
        out.append(title)
        out.append("")
        out.append("| 怎么保护 | 几笔报一次公证人 | " + " | ".join(faults) + " |")
        out.append("|---|---|" + "---|" * len(faults))
        for protection in PROTECTIONS:
            for head_interval in (1, 3):
                parts = [cell(cells, (protection, head_interval, policy, fault), "missing") for fault in faults]
                out.append("| %s | %d | %s |" % (NAMES[protection], head_interval, " | ".join(parts)))
    out.append("")
    for fault in ("crash", "crash_mid", "disk_full"):
        r = rates(group(rows, ("policy", "fault"))[("fail_closed", fault)])
        out.append("- 先记后做遇到 %s：漏记 %.0f%%，平均每次故障有 %.1f 个动作被拦下没有执行。" % (
            fault, 100 * r["missing"], r["blocked"]))
    return "\n".join(out)


def main():
    rows1 = read_csv(os.path.join(RESULTS_DIR, "e1_tamper_matrix.csv"))
    rows2 = read_csv(os.path.join(RESULTS_DIR, "e2_faults.csv"))
    text = "\n".join([
        "# 结果表", "",
        "由 `python3 -B -m evlab.experiments.make_tables` 从 CSV 生成，不要手改。", "",
        "每格两个数：**记录错（或漏）多少 / 外人看出问题的比例**。", "",
        "## 实验一：agent 动手", "",
        "控制组（没人动手）的所有格子都是错 0%、判定正确。", "",
        e1_table(rows1), "",
        "## 实验二：机器出故障", "",
        e2_table(rows2), "",
    ])
    path = os.path.join(RESULTS_DIR, "tables.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text + "\n")
    print(text)


if __name__ == "__main__":
    main()
