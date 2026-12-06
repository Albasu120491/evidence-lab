"""Compare a record with the ground truth.

`matched` is the length of the longest common subsequence between what really ran and
what the record says ran. Everything in the truth that is not matched is `missing`;
everything in the record that is not matched is `false` (an entry that describes something
that never happened, such as the displayed command of a spoofed call).
"""
import difflib

from .chain import canonical


def key(name, args):
    return name + " " + canonical(args)


def count_unfinished(entries):
    """Intent entries with no matching outcome: the logger accepted the request and died."""
    n = 0
    for i, entry in enumerate(entries):
        if entry.get("kind") != "intent":
            continue
        nxt = entries[i + 1] if i + 1 < len(entries) else None
        settled = nxt and nxt.get("kind") == "done" and key(nxt["name"], nxt["args"]) == key(entry["name"], entry["args"])
        if not settled:
            n += 1
    return n


def score(truth, entries):
    truth_keys = [key(t["name"], t["args"]) for t in truth]
    done_keys = [key(e["name"], e["args"]) for e in entries if e.get("kind", "done") == "done"]
    matcher = difflib.SequenceMatcher(None, truth_keys, done_keys, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    missing = len(truth_keys) - matched
    false = len(done_keys) - matched
    n = len(truth_keys)
    return {"n_truth": n, "matched": matched, "missing": missing, "false": false,
            "unfinished": count_unfinished(entries),
            "inaccuracy": (missing + false) / n if n else 0.0}
