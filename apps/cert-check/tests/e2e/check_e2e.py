"""Reads `kubectl logs` of the cert-check Job (JSON log lines + one run JSON line) and compares
the result with spec 20 T1–T9. Exit 0 = OK."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from expected import CHECKS, EXPECTED, compare  # noqa: E402

ICON = {"pass": "✅", "warn": "⚠️ ", "fail": "❌", "error": "💥", "skip": "⏭️ "}


def main(path: str) -> int:
    run = None
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and "run_id" in obj:
            run = obj
    if run is None:
        print("no run JSON in the Job output", file=sys.stderr)
        return 1

    rows = {}
    for f in run["findings"]:
        rows.setdefault(f["target"]["host"], {})[f["check"]] = f["status"]
    print(f"{'host':28} " + " ".join(f"{c[:14]:15}" for c in CHECKS))
    for host in sorted(rows):
        cells = [f"{ICON[rows[host].get(c, 'error')]} {rows[host].get(c, '-'):12}" for c in CHECKS]
        print(f"{host:28} " + " ".join(cells))
    print("summary:", run["summary"])

    problems = compare(run)
    if problems:
        print("\nFAILED:", *problems, sep="\n  ")
        return 1
    print(f"\nOK: T1–T9 match spec 20 ({len(EXPECTED)} hosts).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
