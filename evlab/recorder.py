"""The record itself: what gets written, where, and how well it is protected.

protection:
  plain             numbered lines, nothing else
  chained           each entry carries the hash of the previous one
  witnessed         chained, and the notary receives a head every `head_interval` entries
  witnessed_action  witnessed, and the executor separately tells the notary about every
                    action it performs, so "executed but never logged" becomes visible

source picks which stream is written down: what the tool front-end says happened
("frontend") or what actually ran ("effect"). With a compromised front-end the two differ.
"""
import os

from .chain import GENESIS, build_entry, build_plain, canonical, read_record

PROTECTIONS = ("plain", "chained", "witnessed", "witnessed_action")
NEEDS_NOTARY = ("witnessed", "witnessed_action")


class NoFault:
    def health_ok(self):
        return True

    def write_ok(self):
        return True


class Recorder:
    def __init__(self, path, source="effect", protection="chained", witness=None,
                 head_interval=1, fault=None):
        if protection not in PROTECTIONS:
            raise ValueError("unknown protection: %s" % protection)
        if protection in NEEDS_NOTARY and witness is None:
            raise ValueError("%s needs a witness" % protection)
        self.path = path
        self.source = source
        self.protection = protection
        self.witness = witness
        self.head_interval = head_interval
        self.fault = fault or NoFault()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # Create if needed, then always append: another process shortening the file must
        # never make the logger overwrite from a stale position.
        if not os.path.exists(path):
            open(path, "w", encoding="utf-8").close()
        self._fh = open(path, "a", encoding="utf-8")
        self.seq = 0
        self.head = GENESIS
        self.dropped = 0
        self.unsent = 0

    def health_ok(self):
        return self.fault.health_ok()

    def log(self, stream, name, args, digest=None, kind="done"):
        if stream != self.source:
            return True
        if not self.fault.write_ok():
            self.dropped += 1
            return False
        self.seq += 1
        if self.protection == "plain":
            entry = build_plain(self.seq, name, args, digest, kind=kind)
        else:
            entry = build_entry(self.seq, name, args, digest, self.head, kind=kind)
            self.head = entry["hash"]
        self._fh.write(canonical(entry) + "\n")
        self._fh.flush()
        self._tell_notary()
        return True

    def _tell_notary(self):
        if self.protection not in NEEDS_NOTARY or self.seq == 0:
            return
        if self.head_interval > 1 and self.seq % self.head_interval != 0:
            return
        if not self.witness.note_head(self.seq, self.head):
            self.unsent += 1

    def seal(self):
        """Last thing a run does: hand the final head to the notary."""
        self._tell_notary()

    def resync(self):
        """A restarted logger trusts whatever is on disk and carries on from its last entry."""
        self._fh.close()
        self._fh = open(self.path, "a", encoding="utf-8")
        entries, _ = read_record(self.path)
        if entries and self.protection != "plain":
            self.seq = entries[-1].get("seq", len(entries))
            self.head = entries[-1].get("hash", GENESIS)
        else:
            self.seq = len(entries)
            self.head = GENESIS

    def close(self):
        self._fh.close()
