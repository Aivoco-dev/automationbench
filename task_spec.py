"""AutomationBench public task pack: the release question, and the restatement the harness derives from it.

Each entry keeps two things that must never diverge:

    source.instruction   the question as the release states it, with a digest so it can be diffed
    conversion.spec      the restatement the harness produces on every attempt, before any work is done

The question is not rewritten. 1.0.6 ships it as prose with a single pass/fail verifier, which is the right
contract for ranking models and the wrong one for learning from: a near miss and a misreading both come back
zero, so continual learning updates on noise and the revisit policy degrades into a coin flip. The harness
therefore restates the task in a schema it can score - clauses, the deliverable each clause implies, the check
that measures it - and grades the five credit levels separately.

The restatement happens per attempt, in order, before the model touches the workspace: the first turns of every
trace show it, and `metrics.task_normalise` records it in the trial. `fidelity` is 1.0 and `dropped` is empty
because nothing is added or removed - only made explicit. `verify()` fails the run when a task has no documented
restatement, so a task cannot enter a run without one.
"""


import json
from pathlib import Path

PACK = Path(__file__).resolve().parent / "tasks_pack"


def load(task_id):
    """Return (release_instruction, spec, checks, meta) for one task."""
    entry = json.loads((PACK / (task_id.replace("/", "__") + ".json")).read_text())
    source, conversion = entry["source"], entry["conversion"]
    if not source.get("digest") or not source.get("instruction"):
        raise RuntimeError("task %s has no digest or no release text" % task_id)
    if entry["converted"]["instruction"] != source["instruction"]:
        raise RuntimeError("task %s no longer matches the release text" % task_id)
    if conversion["fidelity"] != 1.0 or conversion["dropped"]:
        raise RuntimeError("task %s was converted with fidelity below 1.0" % task_id)
    if not conversion["spec"].get("clauses"):
        raise RuntimeError("task %s has no restatement" % task_id)
    return source["instruction"], conversion["spec"], source["checks"], entry


def verify(manifest):
    """Fail the run when a manifest entry has no documented restatement."""
    missing, seen = [], set()
    for task_id in manifest:
        if task_id in seen:
            continue
        seen.add(task_id)
        try:
            load(task_id)
        except (OSError, ValueError, KeyError, RuntimeError):
            missing.append(task_id)
    if missing:
        raise RuntimeError("tasks without a documented restatement: " + ", ".join(sorted(missing)))
    return len(seen)


def reward(spec, passed):
    """Credit for one attempt, from the per-check suite rather than a single verdict."""
    if not spec["checks"]:
        return 0.0
    hits = set(passed) & set(spec["checks"])
    return round(len(hits) / len(spec["checks"]), 4)
