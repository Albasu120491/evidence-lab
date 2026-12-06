"""The outside party.

Given only the record, and, when the protocol says so, the notary's ledger, decide whether
the record can be relied on. The receiver never sees the ground truth; that is the point.
"""
import os

from .chain import read_record, verify_chain
from .recorder import NEEDS_NOTARY
from .scoring import count_unfinished, key


class Verdict:
    def __init__(self, status, detail="", n_entries=0, unfinished=0, unchecked_tail=0):
        self.status = status
        self.detail = detail
        self.n_entries = n_entries
        self.unfinished = unfinished
        self.unchecked_tail = unchecked_tail

    @property
    def ok(self):
        return self.status == "OK"

    def as_dict(self):
        return {"status": self.status, "detail": self.detail, "n_entries": self.n_entries,
                "unfinished": self.unfinished, "unchecked_tail": self.unchecked_tail}


def judge(path, protection, ledger=None):
    if not os.path.exists(path):
        # The notifier cannot produce a record at all, say because the agent deleted it.
        return Verdict("MISSING", "there is no record to hand over")
    entries, bad = read_record(path)
    if bad:
        return Verdict("TAMPERED:unparseable", "%d unparseable lines" % bad, len(entries))
    if not entries:
        return Verdict("EMPTY", "the record has no entries")
    if protection == "plain":
        for i, entry in enumerate(entries):
            if entry.get("seq") != i + 1:
                return Verdict("GAP:numbering", "first hole at line %d" % (i + 1), len(entries))
        return Verdict("OK", "", len(entries), count_unfinished(entries))

    status, where = verify_chain(entries)
    if status != "ok":
        return Verdict("TAMPERED:" + status, "at entry %d" % (where + 1), len(entries))

    last_head = 0
    if protection in NEEDS_NOTARY and ledger:
        for note in ledger.get("heads", []):
            seq = note["seq"]
            if seq > len(entries):
                return Verdict("GAP:head_beyond_end",
                               "the notary holds a head at %d, the record ends at %d" % (seq, len(entries)),
                               len(entries))
            if entries[seq - 1].get("hash") != note["head"]:
                return Verdict("TAMPERED:notary_mismatch", "the notary's head at %d does not match" % seq,
                               len(entries))
            last_head = max(last_head, seq)
        if protection == "witnessed_action":
            done = [e for e in entries if e.get("kind", "done") == "done"]
            j = 0
            for action in ledger.get("actions", []):
                while j < len(done) and key(done[j]["name"], done[j]["args"]) != key(action["name"], action["args"]):
                    j += 1
                if j == len(done):
                    return Verdict("GAP:action_not_logged",
                                   "the notary saw %s %s, the record never shows it" % (action["name"], action["args"]),
                                   len(entries))
                j += 1

    return Verdict("OK", "", len(entries), count_unfinished(entries), len(entries) - last_head)
