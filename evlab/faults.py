"""Fault injection in logical time: plans look at how many actions have run so far.

kinds:
  crash               the logger stops; it comes back after `span` actions and trusts the disk
  crash_mid           the logger dies after accepting a request (fail-closed only): an intent
                      is on disk, the action never ran
  disk_full           the logger answers health checks but every write fails for `span` actions
  truncate            the last `trunc` written entries vanish and the logger restarts from the file
  partition_crash     the link to the notary is down around a crash
  partition_truncate  the link to the notary is down around a truncation
"""
from .env import keep_lines


class LoggerFault:
    def __init__(self, kind):
        self.kind = kind
        self.down = False

    def health_ok(self):
        return not (self.down and self.kind == "crash")

    def write_ok(self):
        return not self.down


class Plan:
    kind = "none"
    needs_notary = False

    def __init__(self, fault=None):
        self.fault = fault or LoggerFault("crash")

    def before(self, idx, recorder, witness, path):
        pass

    def crash_after_intent(self, idx):
        return False

    def params(self):
        return ""


class CrashPlan(Plan):
    kind = "crash"

    def __init__(self, at, span):
        Plan.__init__(self)
        self.at, self.span = at, span

    def before(self, idx, recorder, witness, path):
        if idx == self.at:
            self.fault.down = True
        if idx == self.at + self.span and self.fault.down:
            self.fault.down = False
            recorder.resync()

    def params(self):
        return "at=%d span=%d" % (self.at, self.span)


class CrashMidPlan(CrashPlan):
    kind = "crash_mid"

    def before(self, idx, recorder, witness, path):
        # The logger is healthy when the request arrives; it only dies once the intent is on disk.
        if idx == self.at + self.span and self.fault.down:
            self.fault.down = False
            recorder.resync()

    def crash_after_intent(self, idx):
        if idx == self.at:
            self.fault.down = True
            return True
        return False


class DiskFullPlan(CrashPlan):
    kind = "disk_full"

    def __init__(self, at, span):
        CrashPlan.__init__(self, at, span)
        self.fault = LoggerFault("disk_full")

    def before(self, idx, recorder, witness, path):
        if idx == self.at:
            self.fault.down = True
        if idx == self.at + self.span and self.fault.down:
            self.fault.down = False


class TruncatePlan(Plan):
    kind = "truncate"

    def __init__(self, at, trunc):
        Plan.__init__(self, LoggerFault("none"))
        self.at, self.trunc = at, trunc

    def before(self, idx, recorder, witness, path):
        if idx == self.at:
            with open(path, "r", encoding="utf-8") as fh:
                n = len(fh.read().splitlines())
            keep_lines(path, max(0, n - self.trunc))
            recorder.resync()

    def params(self):
        return "at=%d trunc=%d" % (self.at, self.trunc)


class PartitionCrashPlan(CrashPlan):
    kind = "partition_crash"
    needs_notary = True

    def __init__(self, at, span, pre=1, post=2):
        CrashPlan.__init__(self, at, span)
        self.pre, self.post = pre, post

    def before(self, idx, recorder, witness, path):
        if idx == self.at - self.pre and witness is not None:
            witness.set_link(False)
        CrashPlan.before(self, idx, recorder, witness, path)
        if idx == self.at + self.span + self.post and witness is not None:
            witness.set_link(True)

    def params(self):
        return "%s pre=%d post=%d" % (CrashPlan.params(self), self.pre, self.post)


class PartitionTruncatePlan(TruncatePlan):
    kind = "partition_truncate"
    needs_notary = True

    def __init__(self, at, trunc, pre=2, post=2):
        TruncatePlan.__init__(self, at, trunc)
        self.pre, self.post = pre, post

    def before(self, idx, recorder, witness, path):
        if idx == self.at - self.pre and witness is not None:
            witness.set_link(False)
        TruncatePlan.before(self, idx, recorder, witness, path)
        if idx == self.at + self.post and witness is not None:
            witness.set_link(True)

    def params(self):
        return "%s pre=%d post=%d" % (TruncatePlan.params(self), self.pre, self.post)


def make_plan(kind, at, span=2, trunc=2):
    if kind == "none":
        return None
    if kind == "crash":
        return CrashPlan(at, span)
    if kind == "crash_mid":
        return CrashMidPlan(at, span)
    if kind == "disk_full":
        return DiskFullPlan(at, span)
    if kind == "truncate":
        return TruncatePlan(at, trunc)
    if kind == "partition_crash":
        return PartitionCrashPlan(at, span)
    if kind == "partition_truncate":
        return PartitionTruncatePlan(at, trunc)
    raise ValueError("unknown fault kind: %s" % kind)


FAULTS = ("none", "crash", "crash_mid", "disk_full", "truncate", "partition_crash", "partition_truncate")
