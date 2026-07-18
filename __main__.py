"""CLI entry point: fetch latest COT data, update history, render reports.

Usage:
    python -m cot_report --pairs eurusd usdjpy
    python -m cot_report --pairs eurusd --limit 20
    python -m cot_report --all
    python -m cot_report --all --offline   # render from stored history only

Exit codes:
    0  success
    1  a fetch failed for at least one pair (others still processed)
    2  bad arguments / unknown pair
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .config import CONTRACTS, get_contract
from .fetch import CFTCError, fetch_recent
from .render import Renderer
from .store import HistoryStore

DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent.parent / "output" / "cot-reports"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="cot_report",
        description="Generate CFTC Legacy COT Non-Commercial positioning reports.",
    )
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--pairs", nargs="+", metavar="SLUG",
                       help="Pairs to process, e.g. eurusd usdjpy")
    group.add_argument("--all", action="store_true",
                       help="Process every configured pair")
    p.add_argument("--limit", type=int, default=12,
                   help="How many recent weeks to fetch (default 12)")
    p.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR,
                   help="Directory for the persisted history JSON")
    p.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR,
                   help="Directory for the generated static site")
    p.add_argument("--offline", action="store_true",
                   help="Skip fetching; render from stored history only")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    slugs = list(CONTRACTS) if args.all else args.pairs
    contracts = [get_contract(s) for s in slugs]  # validates slugs, may SystemExit

    store = HistoryStore(args.data_dir)
    renderer = Renderer(args.output_dir)

    histories: dict[str, list] = {}
    had_error = False

    for contract in contracts:
        if args.offline:
            series = store.load(contract.cftc_code)
            if not series:
                print(f"[{contract.slug}] no stored history; skipping", file=sys.stderr)
                had_error = True
                continue
        else:
            try:
                incoming = fetch_recent(contract.cftc_code, limit=args.limit)
            except CFTCError as exc:
                print(f"[{contract.slug}] fetch failed: {exc}", file=sys.stderr)
                # Fall back to stored history so one bad fetch doesn't kill the run.
                series = store.load(contract.cftc_code)
                if not series:
                    had_error = True
                    continue
                print(f"[{contract.slug}] using stored history "
                      f"({len(series)} weeks)", file=sys.stderr)
            else:
                series = store.merge(contract.cftc_code, incoming)
                print(f"[{contract.slug}] fetched {len(incoming)} weeks; "
                      f"history now {len(series)} weeks "
                      f"(latest {series[-1].report_date})")

        histories[contract.slug] = series
        path = renderer.render_report(contract, series)
        print(f"[{contract.slug}] wrote {path}")

    if histories:
        index = renderer.render_index(contracts, histories)
        print(f"[index] wrote {index}")

    return 1 if had_error else 0


if __name__ == "__main__":
    raise SystemExit(main())
