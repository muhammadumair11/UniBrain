"""PASS/FAIL lines for a scenario, and its exit code."""

results: list[bool] = []


def check(label: str, ok: object, extra: object = "") -> None:
    results.append(bool(ok))
    print("PASS" if ok else "FAIL", label, str(extra)[:200])


def finish() -> None:
    print(f"{sum(results)}/{len(results)} passed")
    raise SystemExit(0 if results and all(results) else 1)
