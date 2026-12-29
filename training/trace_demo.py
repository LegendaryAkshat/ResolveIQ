"""Capture LangSmith runs for the four built-in examples, without opening a workspace."""

import argparse
import os
from pathlib import Path
from typing import get_args

from langsmith.run_trees import RunTree

from server.demo import Scenario, walkthrough

PROJECT = "resolveiq-synthetic"
FIELDS = {"id", "trace_id", "name", "run_type", "start_time", "end_time", "inputs", "outputs"}


def trace_scenario(scenario: Scenario) -> RunTree:
    if scenario not in get_args(Scenario):
        raise ValueError("Only built-in scenarios are supported.")
    run = RunTree(
        name="Investigate sample",
        project_name=PROJECT,
        run_type="chain",
        inputs={"scenario": scenario},
    )
    finding = walkthrough(scenario)["finding"]
    report = finding.report
    run.end(
        outputs={
            "outcome": finding.outcome,
            "source_count": len(report.sources),
            "conflict_count": len(report.conflicts),
            "timings_ms": report.timings_ms,
        }
    )
    return run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/demo-traces.jsonl"))
    parser.add_argument(
        "--publish", action="store_true", help="Also send synthetic runs to LangSmith"
    )
    args = parser.parse_args()
    if args.publish and not os.getenv("LANGSMITH_API_KEY"):
        parser.error("--publish needs LANGSMITH_API_KEY")
    runs = [trace_scenario(scenario) for scenario in get_args(Scenario)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(run.model_dump_json(include=FIELDS) + "\n" for run in runs), encoding="utf-8"
    )
    print(f"Saved {len(runs)} local LangSmith runs to {args.output}")
    if args.publish:
        for run in runs:
            run.post()
        runs[0].client.flush()


if __name__ == "__main__":
    main()
