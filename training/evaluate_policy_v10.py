"""Score the locked v10 scenarios using the v9 evidence format and scoring rules."""

import argparse

from training.evaluate_policy_v9 import ROOT, report

FIXTURE = ROOT / "tests/fixtures/policy_v10_holdout.csv"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("det", "hybrid", "minilm"), default="hybrid")
    report(mode=parser.parse_args().mode, fixture=FIXTURE)
