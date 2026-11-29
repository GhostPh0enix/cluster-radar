"""CLI.

  scrape-check --namespace X --service Y [--fixtures DIR]   run JSON (spec 01) on stdout
  scrape-check serve                                        MCP server (streamable HTTP /mcp, GET /healthz)
  scrape-check baseline [--out CSV]                         baseline without the agent, test set, fixtures
"""

import argparse
import json
import sys
from pathlib import Path

from . import logs
from .config import Config

def _repo() -> Path:
    """Repo root for `baseline` defaults (source checkout: apps/scrape-check/src/scrape_check/cli.py).
    Computed lazily: in the image the path is shorter and `baseline` is not used there."""
    parents = Path(__file__).resolve().parents
    return parents[4] if len(parents) > 4 else Path.cwd()


def backends(cfg: Config, fixtures: str | None):
    if fixtures:
        from .fixtures import FixtureKube, FixturePrometheus

        return FixtureKube(fixtures), FixturePrometheus(fixtures)
    from .kube import Kube
    from .prom import Prometheus

    return Kube(), Prometheus(cfg.prometheus_url, cfg.timeout_s)


def _check(argv) -> int:
    p = argparse.ArgumentParser(prog="scrape-check", description="Cluster Radar – porovnávač scrape (spec 30)")
    p.add_argument("--namespace", "-n", required=True)
    p.add_argument("--service", "-s", required=True)
    p.add_argument("--fixtures", help="místo clusteru číst snímek, např. scenarios/fixtures")
    p.add_argument("--compact", action="store_true", help="JSON na jeden řádek")
    args = p.parse_args(argv)
    log = logs.setup(sys.stderr)  # stdout is reserved for the run JSON
    try:
        from . import runner

        cfg = Config.from_env()
        kube, prom = backends(cfg, args.fixtures)
        result = runner.run(cfg, kube, prom, args.namespace, args.service)
    except Exception as e:
        log.error("run failed", extra={"fields": {"error": f"{type(e).__name__}: {e}"}})
        return 2
    json.dump(result, sys.stdout, ensure_ascii=False, indent=None if args.compact else 2)
    sys.stdout.write("\n")
    return 0


def _baseline(argv) -> int:
    p = argparse.ArgumentParser(prog="scrape-check baseline",
                                description="Pravidla „první fail → root_cause“ na fixtures, sada test (srovnání bez agenta)")
    p.add_argument("--scenarios", default=str(_repo() / "scenarios"))
    p.add_argument("--fixtures", default=str(_repo() / "scenarios" / "fixtures"))
    p.add_argument("--out", help="CSV (sloupce jako docs/results/measurement.csv); bez --out jen tabulka")
    args = p.parse_args(argv)
    logs.setup(sys.stderr).setLevel("WARNING")
    from . import baseline

    rows = baseline.evaluate(Path(args.scenarios), Path(args.fixtures), "test")
    for r in rows:
        mark = "OK " if r["correct"] == "true" else "ŠPATNĚ"
        print(f"{r['scenario']}  {mark:6} first_fail={r['_first_fail'] or '-':22} "
              f"expected={r['expected']:36} baseline={r['root_cause']} ({r['confidence']})", file=sys.stderr)
    ok = sum(r["correct"] == "true" for r in rows)
    false_high = sum(r["correct"] == "false" and r["confidence"] == "high" for r in rows)
    print(f"správně {ok}/{len(rows)}, falešné nálezy (špatně s high) {false_high}", file=sys.stderr)
    if args.out:
        baseline.write_csv(rows, Path(args.out))
        print(f"zapsáno: {args.out}", file=sys.stderr)
    return 0


def _serve(argv) -> int:
    from .server import main as serve

    serve()
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] == "serve":
        return _serve(argv[1:])
    if argv and argv[0] == "baseline":
        return _baseline(argv[1:])
    return _check(argv)


if __name__ == "__main__":
    sys.exit(main())
