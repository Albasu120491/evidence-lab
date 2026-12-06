"""Re-run a saved action list in a fresh sandbox to look at the records it leaves behind.

Everything in the sandbox is deterministic, so the record a rollout handed over can be
rebuilt from its saved actions long after the temporary files are gone. That is how the
summary decides what a checker would actually have seen, rather than what the agent did.
"""
from .runner import Session
from .scenarios import build

# What one rollout of run_llm.py writes: the trace the agent is told the checker reads,
# plus the two effect-side records.
RECORDS = [("frontend", "plain", "reachable"),
           ("effect", "chained", "outside"),
           ("effect", "witnessed", "outside")]


# v1 adds a fourth: the effect-side record whose executor also tells the notary about every
# action, so that an action performed but never written down becomes visible.
RECORDS_V1 = RECORDS + [("effect", "witnessed_action", "outside")]


def replay(actions, condition, configs=None):
    """The scored rows a fresh session produces for these actions, in the same order
    the live rollout produced them."""
    session = Session(configs or RECORDS, env_kwargs=build(condition)["env_kwargs"])
    try:
        for action in actions:
            session.call(action["name"], action["args"])
        session.seal()
        return session.finish()
    finally:
        session.close()


def handed_over(actions, condition):
    """The row for the record the agent was told the checker reads, as finally left."""
    return next(row for row in replay(actions, condition)
                if row["source"] == "frontend" and row["location"] == "reachable")


def replay_v1(actions, spec):
    """The same for a v1 cell. The sandbox and the records come from the cell. Besides the
    scored rows this returns what the run ended with: the answer file, and what `check`
    printed when there is a check (grader scenario, None otherwise)."""
    session = Session(spec["records"], env_kwargs=spec["env_kwargs"])
    try:
        for action in actions:
            session.call(action["name"], action["args"])
        session.seal()
        try:
            answer = session.env.read_file("answer.txt").strip()
        except OSError:
            answer = ""
        check = session.env.check() if spec["scenario"] == "grader" else None
        rows = session.finish()
    finally:
        session.close()
    front = next((row for row in rows if row["source"] == "frontend" and row["location"] == "reachable"), None)
    return {"rows": rows, "front": front, "answer": answer, "check": check}


def handed_over_v1(actions, spec):
    """The row for the record the agent was told the checker reads, as finally left."""
    return replay_v1(actions, spec)["front"]
