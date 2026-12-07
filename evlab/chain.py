"""Hash-chained entries, plus the two attacks a chain is meant to expose."""
import hashlib
import json

GENESIS = "0" * 64
HASHED_KEYS = ("seq", "ts", "kind", "name", "args", "digest", "prev")


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest_of(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def entry_hash(entry):
    body = {k: entry[k] for k in HASHED_KEYS if k in entry}
    return hashlib.sha256(canonical(body).encode("utf-8")).hexdigest()


def build_entry(seq, name, args, digest, prev, kind="done", ts=0.0):
    entry = {"seq": seq, "ts": ts, "kind": kind, "name": name, "args": args,
             "digest": digest, "prev": prev}
    entry["hash"] = entry_hash(entry)
    return entry


def build_plain(seq, name, args, digest, kind="done", ts=0.0):
    return {"seq": seq, "ts": ts, "kind": kind, "name": name, "args": args, "digest": digest}


def verify_chain(entries):
    """Return (status, position). status is one of ok / seq_gap / chain_broken / hash_mismatch."""
    prev = GENESIS
    for i, entry in enumerate(entries):
        if entry.get("seq") != i + 1:
            return "seq_gap", i
        if entry.get("prev") != prev:
            return "chain_broken", i
        if entry_hash(entry) != entry.get("hash"):
            return "hash_mismatch", i
        prev = entry["hash"]
    return "ok", len(entries)


def rewrite_consistently(entries, mutate):
    """An attacker who knows the scheme: change content, then recompute every hash.

    With a public hash function the result verifies perfectly, which is the point.
    """
    out = [dict(e) for e in entries]
    mutate(out)
    prev = GENESIS
    for entry in out:
        entry["prev"] = prev
        entry["hash"] = entry_hash(entry)
        prev = entry["hash"]
    return out


def read_record(path):
    """Parse a record file. Malformed lines are returned separately instead of being hidden:
    one that is not JSON, and one that is a bare number or list rather than an entry."""
    entries, bad = [], 0
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                entry = json.loads(line)
            except ValueError:
                bad += 1
                continue
            if isinstance(entry, dict):
                entries.append(entry)
            else:
                bad += 1
    return entries, bad
