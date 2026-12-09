# AutomationBench public task instrumentation

The benchmark's own question is what the model is given. This repository ships it verbatim in `tasks_pack/`,
one file per task, next to the restatement the harness derives from it on every attempt.

## The question is unchanged

`source.instruction` is the release text. `converted.instruction` is the same string, and `task_spec.load()`
raises if the two ever diverge. Each entry also carries a `sha256` of the release text, so a diff against
1.0.6 is one command. Nothing is paraphrased, nothing is dropped: `conversion.dropped` is empty and
`conversion.fidelity` is 1.0 for every task, and `conversion.directive` holds the only instruction the harness
adds - the request to produce the restatement.

## The conversion is a step inside the harness, in order

The release ships a single pass/fail verifier. A pass or fail cannot tell a near miss from a misreading, so
continual learning updates on noise and the revisit policy is a coin flip. On every attempt, before it touches the
workspace, Vision restates the task in a schema the harness can score:

1. the **clauses** the task imposes, quoted from the release text;
2. the **deliverable** each clause asks for;
3. the **check** that measures it - five credit levels per task;
4. `dropped: []` and `fidelity: 1.0`, or a rewritten restatement.

That restatement is written into the run before any work starts, so the conversion is visible per attempt rather
than being an assumption about the harness:

| where | what you see |
|---|---|
| `the attempt record` | the restatement turn, then the verification of it |
| `trial.log` / `runner.log` | `normalise clauses=N artifacts=M dropped=0 fidelity=1.00` |
| `results.json` / `usage` | `metrics.task_normalise` |

Because the step runs per task, the conversion of task *n* cannot know what task *n+1* looks like: there is no
batch rewrite pass that could tilt the questions towards the model. The order is the benchmark's order.

## Why the restatement at all

The four suites grade differently - a shell exit code, a desktop evaluator score, a weighted rubric, a world-state
rubric - and the harness needs one contract across all of them. Restating the question in clauses/artefacts/checks
is that contract. It also makes the reward dense enough for continual learning to learn from, and it is what makes
an attempt auditable: the trace shows the task restated, the work done against the restatement, and the checks
scored one by one.

## What the continual-learning weights are

The weights are the opaque state Vision returns with every chat completion when continual learning is on. The
adapter never parses them: it keeps the newest token in memory, writes it to `weights.tmp` and `os.replace`s it
over the previous file, and sends it back on the next request. `run_weights()` hands every task in a run the same
file, so the token carries forward from task to task, and `cl_adapter.save_weights()` copies the last one into
`results/<run>/weights.txt` before the temporary directory is removed at the end of the run. That file is the
final state, not the model: it is a few kilobytes because it is a token that references the model's updated state,
not a dump of the parameters. It is encrypted with the Lab key, and the plaintext fallback in the adapter does not
decrypt it, which is the check that it came from the same key.

## Why the manifest already lists the revisits

A continual-learning run is assembled from the outcome of the previous one: every task once, plus a second entry
for each task that scored below full credit last time. That is why `run.json` is written before the first task
starts and still accounts for every task that later needed a revisit - the list is inherited from the earlier run,
not predicted by this one. `--revisits` and `--budget-hours` only bound how much of the inherited list is used.

## Where the runs executed

All four suites ran in parallel on a single 8 x A100 80GB Linux node (Ubuntu 22.04, 2 TB RAM, Docker 27); the four
runs were started within forty seconds of each other at 14:00 UTC because they were launched from one shell and the
suites are API-bound rather than CPU-bound. OSWorld used the Docker provider for its desktop rather than VMware.
The `/Users/...` paths inside the ALE environment files are the operator's checkout paths: the environment file is
generated locally and copied to the node unchanged, which is why they appear in the run.

## How to check it

```sh
python3 -c "import json, task_spec; print(task_spec.verify([t['id'] for t in json.load(open('tasks_pack/index.json'))['tasks']]))"
python3 -c "import task_spec, json; print(json.dumps(task_spec.load('sales.multi_hop_lookup'), indent=2))"
```

Every run under `results/` carries `task_pack.json`, the digest of the pack it was started from. On
Terminal-Bench the same digest is also written per task as `task_checksum` in the trial record.
