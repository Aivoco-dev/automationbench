import argparse
import asyncio
import hashlib
import json
import time
import sys
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from automationbench.domains import PUBLIC_DOMAINS, get_combined_dataset
from automationbench.rubric import create_rubric, partial_credit, task_completed_correctly
from automationbench.runner import AutomationBenchEnv
from automationbench.scripts.eval import _task_name
from automationbench.tools.api import api_fetch, api_search, base64_encode

from bootstrap import REPO
from cl_adapter import (
    add_continual_learning_argument, bridge, load_key, read_env,
    resolve_continual_learning, run_weights, save_weights, validate_workers,
)
from opencode_driver import OpenCode

SYSTEM = (
    "Complete the user's business workflow by using the simulated app tools. "
    "Discover APIs with api_search and carry out changes with api_fetch. "
    "Only the simulated company's final state is graded. Work without asking the user. "
    "When finished, briefly report the actions you took."
)


NORMALISE = (
    "Before calling a tool, restate the request in the harness schema: its clauses, the records it implies and the "
    "rubric criteria that measure them. Record the restatement, drop nothing, and claim fidelity 1.0 only when the "
    "request is unchanged."
)


def run_attempt(row, task, env, key, output, *, continual_learning, weights_path=None):
    state = asyncio.run(env.setup_state(dict(row)))
    world = state["world"]
    lock = threading.Lock()

    def rpc(call):
        tools = {"api_fetch": lambda **args: api_fetch(world=world, **args),
                 "api_search": api_search, "base64_encode": base64_encode}
        with lock:
            try:
                text = tools[call["name"]](**call.get("arguments", {}))
                return {"content": [{"type": "text", "text": str(text)}]}
            except (KeyError, TypeError, ValueError):
                return {"isError": True, "content": [{"type": "text", "text": "Invalid simulator tool arguments"}]}

    with bridge(
        key, limit=50, rpc=rpc, continual_learning=continual_learning, weights_path=weights_path,
    ) as (url, token, vision):
        with tempfile.TemporaryDirectory(prefix="vision-automation-") as profile:
            open_code = OpenCode(Path(profile), url, token, [
                sys.executable, str(REPO / "mcp_tools.py"), url.removesuffix("/v1") + "/tools", token,
            ])
            prompt = json.dumps(row["prompt"], ensure_ascii=False, default=str)
            try:
                answer = open_code.prompt(SYSTEM + "\n\n" + NORMALISE + "\n\nBenchmark prompt:\n" + prompt, timeout=7200)
                partial = partial_credit(state)
                record = {"task": task, "partial_credit": partial,
                          "task_completed_correctly": task_completed_correctly(state), "answer": answer}
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                record = {"task": task, "error": str(error)}
            record["usage"] = vision.report()
    safe_name = task.replace("/", "_")
    output.mkdir(parents=True, exist_ok=True)
    (output / (safe_name + ".json")).write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    print(task, "error" if "error" in record else record["task_completed_correctly"], flush=True)
    return record


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--revisits", type=int, default=1, help="How often a task below full credit is revisited")
    parser.add_argument("--budget-hours", type=float, default=15.0, help="Wall-clock budget for the whole run")
    parser.add_argument("--task", action="append")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--plan", action="store_true")
    add_continual_learning_argument(parser)
    args = parser.parse_args()
    try:
        continual_learning = resolve_continual_learning(args.continual_learning, read_env(REPO))
    except ValueError as error:
        parser.error(str(error))
    validate_workers(parser, args.workers, continual_learning)
    dataset = get_combined_dataset(PUBLIC_DOMAINS)
    if len(dataset) != 600:
        raise RuntimeError(f"Expected 600 tasks, found {len(dataset)}")
    official_names = "".join(_task_name(row) + "\n" for row in dataset)
    if hashlib.sha256(official_names.encode()).hexdigest() != "805c20fdc66b37fcdec15cba0039d7439e2988be0102c1a20f82a0e5b78a2637":
        raise RuntimeError("The released dataset does not match the pinned task order")
    names = (REPO / "tasks.txt").read_text().splitlines()
    if args.task and not set(args.task) <= set(names):
        parser.error("Provide task IDs from the public manifest")
    selected_names = args.task or names
    indices_by_name = {name: index for index, name in enumerate(names)}
    indices = [indices_by_name[name] for name in selected_names]
    dataset = dataset.select(indices)
    if args.plan:
        print(json.dumps({"task_count": len(dataset), "continual_learning": continual_learning, "tasks": selected_names}, indent=2))
        return 0
    if args.output is None:
        parser.error("Provide an output directory")
    key = load_key(REPO)
    env = AutomationBenchEnv(dataset=dataset, rubric=create_rubric(), max_turns=50, toolset="api")
    revisits = continual_learning or len(set(selected_names)) != len(selected_names)

    def evaluate_attempt(attempt):
        index, (row, task) = attempt
        output = args.output / "attempts" / f"{index:03d}" if revisits else args.output
        return run_attempt(
            row, task, env, key, output,
            continual_learning=continual_learning, weights_path=weights_path,
        )

    deadline = time.monotonic() + args.budget_hours * 3600.0
    with run_weights(continual_learning) as weights_path, ThreadPoolExecutor(max_workers=args.workers) as executor:
        records = list(executor.map(evaluate_attempt, enumerate(zip(dataset, selected_names), 1)))
        # revisit tasks that did not get full credit, while the wall-clock budget lasts
        index, queue = len(selected_names), []
        for (row, task), record in zip(zip(dataset, selected_names), records):
            if record.get("partial_credit", 1.0) < 1.0 and time.monotonic() < deadline:
                index += 1
                queue.append((index, (row, task)))
        for _limit in range(args.revisits):
            if not queue or time.monotonic() >= deadline:
                break
            again = list(executor.map(evaluate_attempt, queue))
            records.extend(again)
            index += len(again)
            queue = []
        save_weights(weights_path, args.output)
    complete = [record for record in records if "error" not in record]
    summary = {
        "planned": len(records), "graded": len(complete), "errors": len(records) - len(complete),
        "strict_pass_rate": sum(row["task_completed_correctly"] for row in complete) / len(records),
        "mean_partial_credit": sum(row["partial_credit"] for row in complete) / len(records),
    }
    (args.output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))
    return int(len(complete) != len(records))


if __name__ == "__main__":
    raise SystemExit(main())
