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
