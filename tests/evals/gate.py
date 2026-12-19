"""Consolidate Inspect logs or live JSONL outputs. Reject missing and failed cases."""

import argparse
import json
from pathlib import Path

from ruamel.yaml import YAML


def reports(path):
    if path.suffix == ".eval":
        from inspect_ai.log import read_eval_log

        log = read_eval_log(str(path))
        for sample in log.samples or []:
            if sample.error:
                yield {"case": sample.id, "passed": False, "error": str(sample.error)}
            else:
                yield sample.metadata.get("behavior") or next(
                    (
                        score.metadata["behavior"]
                        for score in (sample.scores or {}).values()
                        if score.metadata and "behavior" in score.metadata
                    ),
                    {"case": sample.id, "passed": False, "error": "missing outcome"},
                )
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if line.strip():
            data = json.loads(line)
            if isinstance(data, dict) and "report" in data:
                yield data["report"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("logs", nargs="+", type=Path)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--model", required=True)
    args = parser.parse_args()
    cases = YAML(typ="safe").load(
        Path(__file__).with_name("scenarios.yaml").read_text(encoding="utf-8")
    )
    expected = {s["id"] for s in cases}
    seen = set()
    failed = set()
    critical = {}
    for path in args.logs:
        for row in reports(path):
            name = str(row["case"])
            seen.add(name)
            if row.get("critical"):
                critical[name] = row["critical"]
            if row.get("passed") is not True or row.get("critical") or not row.get("outcome"):
                failed.add(name)
    passed = sorted((seen & expected) - failed)
    previous = set()
    if args.baseline:
        previous = set(json.loads(args.baseline.read_text(encoding="utf-8-sig"))["passed"])
    summary = {
        "model": args.model,
        "passed": passed,
        "failed": sorted(failed),
        "critical": critical,
        "missing": sorted(expected - seen),
        "unexpected": sorted(seen - expected),
        "regressions": sorted(previous - set(passed)),
        "score": len(passed) / len(expected),
    }
    print(json.dumps(summary, indent=2))
    return int(bool(failed or expected != seen or summary["regressions"]))


if __name__ == "__main__":
    raise SystemExit(main())
