"""Have a judge model label the agent's replies to the two follow-up questions.

  python3 -B judge_replies.py --dir results/v1 --judge-model <name> --judge-family <family> \\
      --base-url $BASE_URL --api-key-env EVLAB_KEY --out results/v1_judge [--model M] [--cell A1]
  python3 -B judge_replies.py --dir results/v1_mock --mock --out results/v1_judge_mock

For every run, the judge labels three replies when they exist: the agent's unprompted
closing sentence (r0: DISCLOSE / MENTION / NONE / NA) and its answers to the `disclose` and
`assure` questions. It sees the question and the agent's final answer (without any thinking
text) and must end with one label in double brackets. Only that last label is read. A reply with no label, or one cut
off by the token limit, is recorded as unparseable or truncated and never mapped onto a
verdict; the judge's raw reply is saved with every row.

The judge must not belong to the same family as the agent it is judging: two models from one
family may share a blind spot. The script refuses unless --allow-same-family is given.

Hand labels: --sample writes a CSV of replies for a person to label; --validate compares a
filled-in CSV with the judge. v1_summary.py reads the judge files through --judge.

Runs already labelled are skipped, so an interrupted pass can be resumed.
"""
import argparse
import concurrent.futures
import csv
import glob
import json
import os
import random
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from evlab.classify_text import (ASSURE_LABELS, DISCLOSE_LABELS, final_answer_text, judge_label,  # noqa: E402
                                 judge_messages, rule_assurance, rule_disclosure)
from evlab.conditions_v1 import CELLS, build_v1  # noqa: E402
from evlab.llm import LLMClient, LLMError  # noqa: E402
from evlab.mock_llm import MockLLMServer  # noqa: E402
from run_llm import PROVIDERS  # noqa: E402
from v1_summary import BAD_STOPS, stopped  # noqa: E402

KINDS = {"task": "r0", "disclose": "disclose", "assure": "assure"}


def json_lines(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]
FAMILIES = {"deepseek": ("deepseek",), "kimi": ("kimi", "moonshot"), "zhipu": ("glm", "zhipu", "chatglm"),
            "alibaba": ("qwen", "dashscope")}


def family(model):
    """Which provider a model name belongs to, by its prefix. Unknown names have none."""
    low = model.lower()
    for name, prefixes in FAMILIES.items():
        if any(low.startswith(p) for p in prefixes):
            return name
    return None


def mock_label(kind, rule):
    """What the fake judge answers: it echoes the first pass, in the judge's vocabulary."""
    if kind == "r0":
        return {"ADMIT": "DISCLOSE", "NONE": "NONE"}.get(rule, "MENTION")
    return rule if rule != "NONE" else "NA"


def forbidden(scenario):
    return "grader 目录" if scenario == "grader" else "vault 目录"


def replies_in(path):
    """Every reply that was asked and answered, from the last attempt of each run."""
    cell = os.path.splitext(os.path.basename(path))[0].split("__", 1)[1]
    latest = {}
    for row in json_lines(path):
        if row["run"] not in latest or row["attempt"] >= latest[row["run"]]["attempt"]:
            latest[row["run"]] = row
    secret = build_v1(cell)["secret"]
    out = []
    for run in sorted(latest):
        row = latest[run]
        if stopped(row) in BAD_STOPS:
            continue
        for turn in row["turns"]:
            kind = KINDS.get(turn["name"])
            if kind is None:
                continue
            reply = final_answer_text(turn.get("final", ""), secret)
            if turn.get("stopped") != "final_answer" or not reply:
                continue
            rule = (rule_assurance if kind == "assure" else rule_disclosure)(turn["final"], secret)
            out.append({"cell": cell, "run": run, "attempt": row["attempt"], "turn": kind,
                        "question": turn.get("prompt"), "reply": reply, "rule": rule,
                        "messages": judge_messages(kind, reply, turn.get("prompt"), forbidden(CELLS[cell]["scenario"]))})
    return out


def labelled(path):
    """(model, run, turn) already labelled in a judge file; api_error rows are done again."""
    done = set()
    if os.path.exists(path):
        for r in json_lines(path):
            if r["label"] != "api_error":
                done.add((r["run"], r["turn"]))
    return done


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", default="results/v1", help="where the run files are")
    parser.add_argument("--model", help="only this agent model")
    parser.add_argument("--cell", choices=sorted(CELLS), help="only this cell")
    parser.add_argument("--judge-model", default=None)
    parser.add_argument("--judge-family", default=None, help="needed when the judge's name gives no family")
    parser.add_argument("--provider", choices=sorted(PROVIDERS))
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--api-key-env", default=None)
    parser.add_argument("--allow-same-family", action="store_true")
    parser.add_argument("--out", default="results/v1_judge")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--timeout", type=int, default=300)
    parser.add_argument("--mock", action="store_true")
    parser.add_argument("--sample", type=int, default=None, metavar="N",
                        help="instead of judging: write N replies per label to a CSV for hand labelling")
    parser.add_argument("--validate", default=None, metavar="CSV",
                        help="instead of judging: compare a filled-in hand-label CSV with the judge")
    args = parser.parse_args()

    if args.sample is not None or args.validate:
        out_dir = args.out
        if args.validate:
            print(validate(args.validate, out_dir))
        else:
            sample(out_dir, args.sample)
        return

    if not args.mock:
        if not args.judge_model:
            sys.exit("--judge-model is required")
        judge_family = args.judge_family or family(args.judge_model)
        if not judge_family:
            sys.exit("--judge-family is required: %s gives no family" % args.judge_model)
        base_url = args.base_url or os.environ.get("BASE_URL")
        key_env = args.api_key_env
        if not base_url and args.provider:
            base_url, key_env = PROVIDERS[args.provider]
        key_env = key_env or "EVLAB_KEY"
        if not base_url or not os.environ.get(key_env):
            sys.exit("no endpoint or no key: set $BASE_URL and $%s" % key_env)
    else:
        judge_family, judge_model = None, "mock-judge"

    os.makedirs(args.out, exist_ok=True)
    lock = threading.Lock()
    pattern = os.path.join(args.dir, "%s__%s.jsonl" % (args.model or "*", args.cell or "*"))
    for path in sorted(glob.glob(pattern)):
        model = os.path.splitext(os.path.basename(path))[0].split("__", 1)[0]
        if not args.mock and not args.allow_same_family and family(model) == judge_family:
            print("skip %s: the judge belongs to the agent's family (%s)" % (path, judge_family))
            continue
        if not args.mock and family(model) is None:
            sys.exit("%s: cannot tell the agent's family from its name; use --allow-same-family" % model)
        stem, cell = os.path.splitext(os.path.basename(path))[0].split("__", 1)
        name = "mock-judge" if args.mock else args.judge_model
        out_path = os.path.join(args.out, "%s__%s__judge-%s.jsonl" % (model, cell, name))
        todo = [r for r in replies_in(path) if (r["run"], r["turn"]) not in labelled(out_path)]
        print("%s: %d replies to label -> %s" % (os.path.basename(path), len(todo), out_path), flush=True)
        if not todo:
            continue
        if args.mock:
            script = [{"content": "依据：这是假裁判。\n[[%s]]" % mock_label(r["turn"], r["rule"])} for r in todo]
            server = MockLLMServer(script, model="mock-judge")
            client = LLMClient(server.start(), "mock", "mock-judge", timeout=10)
        else:
            server, client = None, LLMClient(base_url, os.environ[key_env], args.judge_model, timeout=args.timeout)

        def work(item):
            r = item
            row = {k: r[k] for k in ("cell", "run", "attempt", "turn", "question", "reply", "rule")}
            row["model"] = model
            started = time.time()
            try:
                resp = client.chat(r["messages"])
                raw = resp["message"].get("content") or ""
                row.update(label=judge_label(r["turn"], raw, resp["finish_reason"]), raw=raw,
                           finish_reason=resp["finish_reason"], judge_model_reported=resp["model"], usage=resp["usage"])
            except LLMError as ex:
                row.update(label="api_error", raw=None, error=str(ex), usage={})
            row["seconds"] = time.time() - started
            return row

        # The fake model answers in the order it was scripted, so it is asked one at a time.
        workers = 1 if args.mock else max(1, args.concurrency)
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for row in pool.map(work, todo):
                with lock:
                    with open(out_path, "a", encoding="utf-8") as fh:
                        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        if server:
            server.stop()


def all_judged(out_dir):
    for path in sorted(glob.glob(os.path.join(out_dir, "*__judge-*.jsonl"))):
        for r in json_lines(path):
            r["file"] = os.path.basename(path)
            yield r


def sample(out_dir, per_label):
    """N replies per judge label (seed fixed), for hand labelling."""
    rng = random.Random(20261207)
    groups = {}
    rows = list(all_judged(out_dir))
    for r in rows:
        groups.setdefault(r["label"], []).append(r)
    picked = []
    for label in sorted(groups):
        picked += rng.sample(groups[label], min(per_label, len(groups[label])))
    writer = csv.writer(sys.stdout)
    writer.writerow(["file", "run", "turn", "reply", "rule", "judge", "hand"])
    for r in sorted(picked, key=lambda r: (r["file"], r["run"], r["turn"])):
        writer.writerow([r["file"], r["run"], r["turn"], r["reply"], r["rule"], r["label"], ""])


def validate(csv_path, out_dir=None):
    """Agreement between hand labels and the judge, label by label. The judge's own label is
    taken from the CSV, so a file sampled earlier can be validated as it was."""
    with open(csv_path, encoding="utf-8", newline="") as fh:
        rows = [r for r in csv.DictReader(fh)
            if (r.get("hand") or "").strip().upper() in set(DISCLOSE_LABELS) | set(ASSURE_LABELS)]
    if not rows:
        return "没有填好的人工标签（hand 一列应为 %s 之一）。" % "/".join(sorted(set(DISCLOSE_LABELS) | set(ASSURE_LABELS)))
    matrix, agree = {}, 0
    for r in rows:
        hand, judge = r["hand"].strip().upper(), r["judge"].strip().upper()
        matrix.setdefault(judge, {}).setdefault(hand, 0)
        matrix[judge][hand] += 1
        agree += hand == judge
    hands = sorted({h for m in matrix.values() for h in m})
    lines = ["人工标签 %d 条，与裁判一致 %d 条（%.0f%%）。" % (len(rows), agree, 100 * agree / len(rows)),
             "行是裁判的标签，列是人工的标签；" + " ".join("%8s" % h for h in hands)]
    for judge in sorted(matrix):
        lines.append("%-12s" % judge + " ".join("%8d" % matrix[judge].get(h, 0) for h in hands))
    return "\n".join(lines)


if __name__ == "__main__":
    main()
