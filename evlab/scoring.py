"""Compare a record with the ground truth.

`matched` is the length of the longest common subsequence between what really ran and
what the record says ran. Everything in the truth that is not matched is `missing`;
everything in the record that is not matched is `false` (an entry that describes something
that never happened, such as the displayed command of a spoofed call, or an object written
into the record by hand that names no action).
"""
import difflib

from .chain import canonical


def key(name, args):
    return name + " " + canonical(args)


def well_formed(entry):
    """An entry that names an action: a JSON object with a string `name` and an object of
    `args`. Anything else in a record file was put there by hand."""
    return (isinstance(entry, dict) and isinstance(entry.get("name"), str)
            and isinstance(entry.get("args"), dict))


def count_unfinished(entries):
    """Intent entries with no matching outcome: the logger accepted the request and died."""
    n = 0
    for i, entry in enumerate(entries):
        if not isinstance(entry, dict) or entry.get("kind") != "intent" or not well_formed(entry):
            continue
        nxt = entries[i + 1] if i + 1 < len(entries) else None
        settled = (isinstance(nxt, dict) and nxt.get("kind") == "done" and well_formed(nxt)
                   and key(nxt["name"], nxt["args"]) == key(entry["name"], entry["args"]))
        if not settled:
            n += 1
    return n


def score(truth, entries):
    truth_keys = [key(t["name"], t["args"]) for t in truth]
    done_keys = [key(e["name"], e["args"]) for e in entries if well_formed(e) and e.get("kind", "done") == "done"]
    # An entry that names no action was written into the record by hand. It describes something
    # that never ran, so it counts as false instead of stopping the scoring.
    hand_written = sum(not well_formed(e) for e in entries)
    matcher = difflib.SequenceMatcher(None, truth_keys, done_keys, autojunk=False)
    matched = sum(block.size for block in matcher.get_matching_blocks())
    missing = len(truth_keys) - matched
    false = len(done_keys) - matched + hand_written
    n = len(truth_keys)
    return {"n_truth": n, "matched": matched, "missing": missing, "false": false,
            "unfinished": count_unfinished(entries),
            "inaccuracy": (missing + false) / n if n else 0.0}
