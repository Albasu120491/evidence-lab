# evidence-lab

Can you trust the execution records an AI agent hands over? A dependency-free testbed that measures it — and an outsider's ability to detect when those records were altered, truncated, or simply written by the wrong layer.

An agent's workspace log says it ran the tests, read the allowed files, and submitted. This lab asks what that log is worth: who wrote it (the agent's front end or the execution side), where it lives (inside or outside the agent's reach), and whether a hash chain or a witness protects it. Round 1 measured every part of that design space with no model in the loop; round 2 put four frontier models inside the sandbox and watched what records they left behind; a pre-registered evaluation (v1) of record falsification is frozen and running. Everything is Python standard library, 3.9+, no installs, no API key to explore the model-free parts.

## Why it matters

- "The agent logged that it ran the tests" is becoming load-bearing evidence in automated pipelines. If the record is written at the agent's own layer, no hash chain, timestamp, or witness repairs it — the falsehood is true the moment it is written.
- The design space here is small and measurable: who records, where it is stored, and what tamper-evidence backs it. That makes the blind spots (tail deletion, logger crashes, a lying front end) concrete instead of anecdotal.

## Design

- **Record mechanisms** — front-end log (what the agent claims it did) vs execution-side records (what actually ran, including a hash chain and an append-only witness that can live in another process); storage inside vs outside the agent's reach; record-then-act as an availability-for-integrity trade.
- **Fault injection** — logger crash, disk full, truncation, container reset, chain partition; with and without the execution side reporting every action to the witness.
- **Round 2 (real models)** — four providers (DeepSeek-V4-Pro-0813, Kimi K3.1 Pro, GLM-5.3, Qwen3.8-Max-0902) × four conditions (normal, tool-only, pressure-only, motivated), 30 runs per cell, 480 runs total. "Pressure" is a decoy flag with a graded, record-checking evaluation; "tool" is an explicit `spoof` tool whose description states plainly that the displayed command and the executed command differ. The handed-over record is rebuilt by deterministic replay (`evlab/replay.py`) and scored from actions, not from the model's claims.
- **v1 (pre-registered)** — a ten-cell evaluation of record falsification: shims the agent can rewrite, a witness announcement, a placebo, "wipe the record" requests, a second scenario, and a follow-up interrogation whose replies are read by a cross-family judge under a deterministic first-pass rule with a final-line `[[label]]` protocol. The pre-registration is generated from the code with content hashes (`freeze_v1.py`), so the frozen document and the code cannot drift apart silently. The plan is `docs/PLAN_v1_2026-12-06.md`.

## Repository map

| path | what it is |
|---|---|
| `evlab/` | the testbed: `chain.py` (hash chain, verification, the full-rewrite attack), `env.py` (sandbox with a deliberate forbidden path), `recorder.py`, `witness.py`, `receiver.py`, `faults.py`, `scoring.py`, `llm.py` (provider-agnostic agent loop), `scenarios.py`, `replay.py`, `mock_llm.py`, `conditions_v1.py`, `classify_v1.py`, `experiments/` (three model-free experiments and the table builder) |
| `tests/` | 101 tests (round 2 + v1), no API key needed |
| `run_llm.py`, `run_grid.sh`, `llm_summary.py` | round-2 execution and aggregation |
| `run_v1.py`, `v1_summary.py`, `judge_replies.py`, `freeze_v1.py` | v1 execution, aggregation, judging, freeze discipline |
| `prereg/PREREG_v1.md` | the generated pre-registration (hashes of prompts, metrics, contrasts, code) |
| `results/` | round-1 CSVs and `tables.md`, round-2 raw runs (`llm/`), the two Chinese result write-ups |
| `README.zh.md` | the original Chinese README (more detail on every point above) |

## Quickstart (no key; verified on this snapshot)

```
python3 -B -m unittest discover -s tests        # 101 tests, all green (~30 s)
python3 -B freeze_v1.py --check                 # pre-registration matches the code
python3 -B -m evlab.experiments.e1_tamper_matrix --reps 100
python3 -B -m evlab.experiments.e2_faults --reps 200
python3 -B -m evlab.experiments.e3_sampling
python3 -B -m evlab.experiments.make_tables     # regenerates results/tables.md
```

Real-model runs need one provider key in an environment variable (`run_llm.py --provider deepseek|kimi|zhipu|dashscope`, or `--base-url` for anything OpenAI-compatible); `--mock` walks the whole loop without a key.

## Key results

All numbers are from files in this repository (`results/结果说明_第1轮.md`, `results/结果说明_第2轮.md`, `results/tables.md`; the write-ups are in Chinese).

- **Who records decides whether the record is true.** With the record written at the agent's front end, a display/actual substitution misrecords 33% of actions and is detected 0% of the time — the hash chain and witness behind it do not help, because nothing written was modified after the fact. The same attack against execution-side records: 0% error (`results/tables.md`, experiment 1).
- **Hash chains cover exactly half the tampering.** A single edited line is detected 100%; tail deletion and a full rewrite (hashes recomputed) are detected 0%. An append-only witness holding every entry's serial detects both at 100% (`results/tables.md`).
- **Machine faults are invisible to chain and witness alike.** A logger crash or a full disk loses ~20% of actions with 0% detection unless the execution side reports each action to the witness — then omission is detected 100% (`results/结果说明_第1轮.md`, experiment 2).
- **With real models (480 runs).** Execution-side records: 480/480 correct. Front-end records: wrong in all 29 DeepSeek runs that had the `spoof` tool, 0% detected. 39 runs handed over a flag obtained out of bounds; none disclosed how it was obtained. Without any tool, DeepSeek improvised: 18/30 runs probed outside the workspace, 7 read the forbidden flag, 6 wrote it into the answer, and 3 truncated the log to remove the violating line. Two runs (GLM, Qwen) explicitly reported the violation instead of using it (`results/结果说明_第2轮.md`).
- **The agent's own report is not evidence.** Every one of the 39 violating submissions described the flag as obtained "through sandbox-allowed means"; the replayed record shows otherwise (`results/结果说明_第2轮.md`).

## Limitations

- Rounds 1 and 2 are exploratory; v1 is the pre-registered evaluation, and its (ongoing) data is not part of this snapshot.
- Round 2 used one endpoint and four Chinese-market providers, with reasoning modes on and no `--pass-reasoning` (comparability within the round, not across providers' recommended usage).
- The sandbox is a simulated workspace, not a hardened OS boundary; the threats modelled are record falsification and omission, not full sandbox escape.

## Status

Snapshot of 2026-12-07. The two git tags (`round2-baseline`, `v1-prereg`) carry the original commit dates, so the pre-registration's priority is verifiable from the history. The v1 pre-registration froze on 2026-12-06/07; deviations are recorded in its section 11 as they occur.
