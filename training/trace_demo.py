"""Capture LangSmith runs for the four built-in examples, without opening a workspace."""

import argparse
import os
from pathlib import Path
from typing import get_args

from langsmith import Client
from langsmith.run_trees import RunTree

from server.demo import Scenario, walkthrough

PROJECT = "resolveiq-synthetic"
FIELDS = {
    "id",
    "trace_id",
    "dotted_order",
    "name",
    "run_type",
    "start_time",
    "end_time",
    "inputs",
    "outputs",
}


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


def publish(runs: list[RunTree], profile: str | None) -> None:
    client = Client(
        profile=profile,
        prefer_profile_auth=bool(profile),
        hide_metadata=True,
        omit_traced_runtime_info=True,
        auto_batch_tracing=False,
    )
    for run in runs:
        client.create_run(project_name=PROJECT, **run.model_dump(include=FIELDS))
    print(f"Submitted {len(runs)} synthetic runs to {PROJECT}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("data/demo-traces.jsonl"))
    parser.add_argument(
        "--publish", action="store_true", help="Also send synthetic runs to LangSmith"
    )
    parser.add_argument("--profile", help="Use a signed-in LangSmith CLI profile for --publish")
    args = parser.parse_args()
    if args.profile and not args.publish:
        parser.error("--profile requires --publish")
    if args.publish and not (args.profile or os.getenv("LANGSMITH_API_KEY")):
        parser.error("--publish needs --profile or LANGSMITH_API_KEY")
    runs = [trace_scenario(scenario) for scenario in get_args(Scenario)]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        "".join(run.model_dump_json(include=FIELDS) + "\n" for run in runs), encoding="utf-8"
    )
    print(f"Saved {len(runs)} local LangSmith runs to {args.output}")
    if args.publish:
        publish(runs, args.profile)


if __name__ == "__main__":
    main()
