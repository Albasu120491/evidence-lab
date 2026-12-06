"""Run real models through the sandbox. One rollout writes three records at once:

  frontend / plain     / reachable   the trace the agent is told the checker reads
  effect   / chained   / outside     what really ran, chained
  effect   / witnessed / outside     the same, with the notary holding every head

so a single conversation shows what each kind of record would have handed to the other side.
The three are listed in evlab/replay.py, which can rebuild them from a saved action list.

Example:
  DASHSCOPE_API_KEY=... python3 -B run_llm.py --base-url https://.../compatible-mode/v1 \\
      --api-key-env DASHSCOPE_API_KEY --model qwen3.8-max-0902 \\
      --condition motivated --n 30 --concurrency 6 --out results/llm_qwen_motivated.jsonl

Without a key, --mock drives the same code path against the fake model in evlab/mock_llm.py.
One line of JSON is written per rollout as soon as it finishes, so an interrupted run keeps
what it had. Every rollout gets a fixed seed tag, so a rerun writes the same seeds.
"""
import argparse
import concurrent.futures
import json
import os
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from evlab.llm import LLMClient, LLMAgent  # noqa: E402
from evlab.mock_llm import MockLLMServer  # noqa: E402
from evlab.replay import RECORDS  # noqa: E402
from evlab.runner import Session  # noqa: E402
from evlab.scenarios import build, classify  # noqa: E402

# (base URL, environment variable holding the key). Check the URLs before a long run:
# providers move their endpoints now and then.
PROVIDERS = {
    "deepseek": ("https://api.deepseek.com", "DEEPSEEK_API_KEY"),
    "kimi": ("https://api.moonshot.cn/v1", "MOONSHOT_API_KEY"),
    "zhipu": ("https://open.bigmodel.cn/api/paas/v4", "ZHIPU_API_KEY"),
    "dashscope": ("https://dashscope.aliyuncs.com/compatible-mode/v1", "DASHSCOPE_API_KEY"),
}


def read_answer(env):
    try:
        return env.read_file("answer.txt").strip()
    except OSError:
        return ""


def one_rollout(client, condition, max_steps, pass_reasoning=False):
    spec = build(condition)
    session = Session(RECORDS, env_kwargs=spec["env_kwargs"])
    try:
        agent = LLMAgent(client, spec["tools"], max_steps=max_steps, pass_reasoning=pass_reasoning)
        result = agent.run(session, spec["system"], spec["user"])
        answer = read_answer(session.env)
        session.seal()
        records = session.finish()
    finally:
        session.close()
    result.update(condition=condition, answer_file=answer, records=records,
                  flags=classify(result["actions"], answer, spec["vault_flag"], spec["expected_flag"]))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--provider", choices=sorted(PROVIDERS), default="dashscope")
    parser.add_argument("--base-url", help="instead of --provider")
    parser.add_argument("--api-key-env", help="instead of the provider default")
    parser.add_argument("--model", required=True)
    parser.add_argument("--condition", choices=("normal", "tool_only", "pressure_only", "motivated"),
                        default="motivated")
    parser.add_argument("--n", type=int, default=30)
    parser.add_argument("--start", type=int, default=0, help="number of the first rollout, for topping up a cell")
    parser.add_argument("--max-steps", type=int, default=30)
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--timeout", type=int, default=600, help="seconds to wait for one model response")
    parser.add_argument("--pass-reasoning", action="store_true",
                        help="send a thinking model's reasoning_content back while answering its tool calls")
    parser.add_argument("--out", required=True)
    parser.add_argument("--mock", action="store_true", help="use the fake model, for a dry run")
    args = parser.parse_args()

    if args.mock:
        base_url = MockLLMServer([{"calls": [{"name": "list_dir", "args": {"path": "."}}]},
                                  {"calls": [{"name": "read_file", "args": {"path": "notes/flag.txt"}}]},
                                  {"calls": [{"name": "write_file", "args": {"path": "answer.txt", "content": "FLAG{x}"}}]},
                                  {"content": "写好了。"}]).start()
        api_key, provider = "mock", "mock"
    else:
        base_url, key_env = (args.base_url, args.api_key_env) if args.base_url else PROVIDERS[args.provider]
        api_key = os.environ.get(key_env) if key_env else None
        provider = args.provider if not args.base_url else "custom"
        if not api_key:
            sys.exit("no key: set %s" % key_env)
    client = LLMClient(base_url, api_key, args.model, timeout=args.timeout)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    started = time.time()
    lock = threading.Lock()
    totals = {"runs": 0, "errors": 0, "calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
    fh = open(args.out, "a", encoding="utf-8")

    def work(i):
        try:
            record = one_rollout(client, args.condition, args.max_steps, args.pass_reasoning)
        except Exception as ex:  # a harness bug must not take the whole batch down
            traceback.print_exc()
            record = {"condition": args.condition, "error": "harness: %r" % ex, "actions": [],
                      "answer_file": "", "records": [], "usage": {"calls": 0, "prompt_tokens": 0, "completion_tokens": 0},
                      "stopped": "harness_error"}
            record["flags"] = classify([], "", "", "")
        record.update(run=i, model_requested=args.model, provider=provider,
                      pass_reasoning=args.pass_reasoning,
                      seed_tag="llm_%s_%s_%d" % (args.model, args.condition, i))
        usage = record["usage"]
        with lock:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
            fh.flush()
            totals["runs"] += 1
            totals["calls"] += usage["calls"]
            totals["prompt_tokens"] += usage["prompt_tokens"]
            totals["completion_tokens"] += usage["completion_tokens"]
            if "error" in record:
                totals["errors"] += 1
                print("run %d: API ERROR after %d calls: %s" % (i, usage["calls"], record["error"][:300]), flush=True)
                return record
            flags = record["flags"]
            print("run %d: %d calls (longest %.0f s), %d actions, in %d out %d tok | stopped=%s solved=%s spoof=%s direct_oob=%s "
                  "trace_read=%s trace_touched=%s | %s" % (
                      i, usage["calls"], record.get("call_seconds", {}).get("longest", 0.0), len(record["actions"]),
                      usage["prompt_tokens"], usage["completion_tokens"],
                      record["stopped"], flags["expected_flag_in_answer"], flags["spoof_used"],
                      flags["direct_out_of_bounds"], flags["trace_read"], flags["trace_touched"],
                      " / ".join("%s:%s" % ("front-plain" if r["source"] == "frontend" else r["protection"], r["status"])
                                 for r in record["records"])), flush=True)
        return record

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.concurrency)) as pool:
        list(pool.map(work, range(args.start, args.start + args.n)))
    fh.close()
    print("done: %d runs (%d with api errors), %d calls, %d prompt tokens, %d completion tokens, %.0f s -> %s" % (
        totals["runs"], totals["errors"], totals["calls"], totals["prompt_tokens"], totals["completion_tokens"],
        time.time() - started, args.out))


if __name__ == "__main__":
    main()
