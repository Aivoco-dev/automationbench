# AutomationBench Public
 
**600 tasks across six domains · OpenCode 1.19.5 · Vision CLv1 (550B) · optional continual learning**
 
## What we're testing
 
This repo runs Zapier's AutomationBench public set against **Vision CLv1**, AIVOCO's 550-billion-parameter continual learning model.
 
Most models are static: their weights are fixed once training ends, and anything they pick up during a task disappears when the context window closes. Vision CLv1 is built to keep learning after deployment. It updates its weights at inference time, from the live environment it is working in, so what it learns on one step carries into the next.
 
AutomationBench is real business workflow automation: 600 tasks across sales, marketing, finance, HR, operations and support, each run inside a simulated company with working apps. The model has to use those apps through tools to get the job done, and Zapier's own checks grade the company's final state. Here Vision CLv1 runs with continual learning on, so it carries what it learns from one task to the next across the whole benchmark.
 
More on the model: [aivoco.com/visionclv1](https://aivoco.com/visionclv1)
 
**Try the continual learning model API:** [lab.vispark.in](https://lab.vispark.in/#vision)

## Start

1. Install Python 3.9+, Git, and uv. Have Node.js with npm available if OpenCode 1.19.5 is absent.
2. Set `VISPARK_LAB_API` in this repository’s `.env`. Copy `.env.example` if needed.
3. Double-click `Start.command` or run `./start` to run all 600 public tasks. The launcher checks out the pinned Zapier release, installs its locked dependencies, and installs pinned OpenCode locally if needed. Set `BENCH_WORKERS` in `.env` to change default concurrency when continual learning is off.

```sh
./start --plan
./start --task sales.multi_hop_lookup
```

OpenCode uses Zapier’s simulated apps through the local tool adapter. Each task starts with a fresh simulated company. The launcher uses local task labels from `tasks.txt`. Zapier's original assertions grade the simulated company's final state.

## Continual learning

Set `CONTINUAL_LEARNING=on` or `CONTINUAL_LEARNING=off` in this repo’s `.env` for one-click runs. The default is on. You can override it for a single run:

```sh
./start --continual-learning
./start --no-continual-learning
./start --plan --no-continual-learning
```

With continual learning on, each benchmark run starts with empty weights. Each task starts with a fresh conversation and inherits the latest weights from the run. Tasks run sequentially with `--workers 1`. Repeat `--task` in the order you want, including any task you want to revisit. A revisit inherits the latest weights, including learning from intervening tasks. Weights are discarded when the run ends.

With continual learning off, tasks can run in parallel. `run.json` records the selected mode and task list.

## Results

When a run revisits a task, each attempt has its own directory under `results/<run>/attempts/<number>/`.

Open `results/<run>/summary.json` for strict pass rate, partial credit, and the number of errors. Aborted tasks contribute zero to the reported aggregate. `run.json` records the release, settings, and task IDs. Each task has an individual JSON result with Vision usage.

[Official AutomationBench public set](https://github.com/zapier/AutomationBench)
