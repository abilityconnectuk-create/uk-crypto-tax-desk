# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Time import, transfer matching and one tax year on made-up Koinly files.

Writes nothing under the repository. Prints one timing line per step and,
with --profile, the busiest functions from cProfile.
"""

from __future__ import annotations

import argparse
import cProfile
import pstats
import sys
import tempfile
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from synthetic_koinly import (  # noqa: E402  # pylint: disable=wrong-import-position
    koinly_files,
    koinly_report_files,
)

from bittytax.web import healthcheck  # noqa: E402  # pylint: disable=wrong-import-position
from bittytax.web.filing import readiness  # noqa: E402  # pylint: disable=wrong-import-position
from bittytax.web.koinly_compare import (  # noqa: E402  # pylint: disable=wrong-import-position
    compare_desk,
    store_report_files,
)
from bittytax.web.report_io import write_json  # noqa: E402  # pylint: disable=wrong-import-position
from bittytax.web.store import Desk  # noqa: E402  # pylint: disable=wrong-import-position


def main() -> None:
    parser = argparse.ArgumentParser(description="Profile the desk on made-up data.")
    parser.add_argument("--rows", type=int, default=4000)
    parser.add_argument("--files", type=int, default=5)
    parser.add_argument("--year", type=int, default=2024)
    parser.add_argument("--reports", action="store_true")
    parser.add_argument("--pairs", type=int, default=0)
    parser.add_argument("--bundle", type=int, default=0)
    parser.add_argument("--profile", action="store_true")
    parser.add_argument("--healthcheck", action="store_true", help="Time each health check step.")
    args = parser.parse_args()
    if args.pairs:
        _pair_bench(args.pairs, args.bundle or args.pairs)
        return
    files = koinly_files(args.rows, args.files)
    print(f"rows={args.rows} files={len(files)} bytes={sum(len(body) for _, body in files)}")
    with tempfile.TemporaryDirectory(prefix="desk-profile-") as folder:
        desk = Desk(Path(folder))
        started = time.perf_counter()
        if args.profile:
            profiler = cProfile.Profile()
            profiler.enable()
            _import_all(desk, files)
            profiler.disable()
            _stats(profiler, "import")
        else:
            _import_all(desk, files)
        imported = time.perf_counter() - started
        print(f"import_seconds={imported:.3f} ledger_rows={len(desk.all_rows())}")
        started = time.perf_counter()
        if args.profile:
            profiler = cProfile.Profile()
            profiler.enable()
            board = readiness(desk, args.year)
            profiler.disable()
            _stats(profiler, "ready")
        else:
            board = readiness(desk, args.year)
        ready = time.perf_counter() - started
        print(
            f"ready_seconds={ready:.3f} year={args.year} "
            f"status={board['status']} disposals_note={board['summary']}"
        )
        started = time.perf_counter()
        again = readiness(desk, args.year)
        cached = time.perf_counter() - started
        print(f"ready_again_seconds={cached:.3f} status={again['status']}")
        if args.reports:
            _time_reports(desk, args.rows)
        if args.healthcheck:
            _time_healthcheck(Path(folder), args.year)


def _time_healthcheck(root: Path, year: int) -> None:
    """Run the health check on a copy of the made-up desk and print each step's time."""
    with tempfile.TemporaryDirectory(prefix="desk-health-") as state:
        found = healthcheck.run(root, [year], Path(state))
    for key, result in sorted({**found["done"], **found["failed"]}.items()):
        print(f"healthcheck {key} seconds={result.get('seconds')} ok={result.get('ok')}")
    print(f"healthcheck_seconds={found['seconds']} live_unchanged={found['live_unchanged']}")


def _import_all(desk: Desk, files: list) -> None:
    for name, payload in files:
        desk.import_bytes(name, payload, "profile")


def _stats(profiler: cProfile.Profile, label: str) -> None:
    print(f"--- {label} ---")
    stats = pstats.Stats(profiler)
    stats.sort_stats("cumulative")
    stats.print_stats(25)


def _time_reports(desk: Desk, row_count: int) -> None:
    """Upload made-up Koinly reports and time the checklist and the comparison."""
    reports = koinly_report_files(row_count)
    _write_rates(desk.root)
    for year, files in reports.items():
        store_report_files(desk.root, year, files)
    started_all = time.perf_counter()
    for year in reports:
        started = time.perf_counter()
        board = readiness(desk, year)
        elapsed = time.perf_counter() - started
        print(
            f"ready_with_reports year={year} seconds={elapsed:.3f} status={board['status']}",
            flush=True,
        )
    print(f"ready_all_years_seconds={time.perf_counter() - started_all:.3f}", flush=True)
    started_all = time.perf_counter()
    for year in reports:
        started = time.perf_counter()
        compared = compare_desk(desk, year)
        elapsed = time.perf_counter() - started
        print(
            f"compare year={year} seconds={elapsed:.3f} rows={len(compared['rows'])} "
            f"unexplained={compared['unexplained']}",
            flush=True,
        )
    print(f"compare_all_years_seconds={time.perf_counter() - started_all:.3f}", flush=True)
    if reports:
        year = next(iter(reports))
        started = time.perf_counter()
        compare_desk(desk, year)
        print(f"compare_cached year={year} seconds={time.perf_counter() - started:.3f}", flush=True)


def _write_rates(root: Path) -> None:
    payload = {}
    start = date(2021, 4, 6).toordinal()
    end = date(2026, 4, 5).toordinal()
    for ordinal in range(start, end + 1):
        payload[f"USD|{date.fromordinal(ordinal).isoformat()}"] = {"price": "0.80"}
    write_json(root / "price-cache.json", payload)


def _pair_bench(pairs: int, bundle_rows: int) -> None:
    """Time one comparison of made-up disposals against a made-up capital-gains file."""
    assets = ("BTC", "ETH", "SOL", "ADA", "DOT", "ATOM", "LINK", "AVAX")
    disposals = []
    lines = ["Date,Asset,Quantity,Cost (USD),Proceeds (USD),Gain (USD),Description"]
    rows = []
    days = set()
    for index in range(max(pairs, bundle_rows)):
        asset = assets[index % len(assets)]
        day = date.fromordinal(date(2025, 4, 6).toordinal() + (index % 360)).isoformat()
        days.add(day)
        if index < pairs:
            disposals.append(
                {
                    "date_iso": day,
                    "asset": asset,
                    "gain": "10.00",
                    "cost": "8.00",
                    "proceeds": "16.00",
                    "disposal_type": "Section 104",
                }
            )
            lines.append(f"{day},{asset},1,8.00,16.00,10.00,sample")
        if index < bundle_rows:
            rows.append(
                {
                    "type": "Trade",
                    "date": day,
                    "asset": asset,
                    "sell_asset": asset,
                    "note": "sample trade",
                    "wallet": "North",
                }
            )
    report = {
        "disposals": disposals,
        "income": {"rows": []},
        "pools": {"end": [], "end_as_of": "2026-04-05"},
        "summary": {},
    }

    class _Bench:
        def __init__(self, root: Path) -> None:
            self.root = root

        def all_rows(self) -> list:
            return rows

        def report(self, year: int) -> dict:
            del year
            return report

    with tempfile.TemporaryDirectory(prefix="desk-pairs-") as folder:
        root = Path(folder)
        write_json(root / "price-cache.json", {f"USD|{day}": {"price": "0.80"} for day in days})
        store_report_files(root, 2026, {"capital_gains": ("\n".join(lines) + "\n").encode()})
        started = time.perf_counter()
        board = compare_desk(_Bench(root), 2026, Decimal("0.01"))
        elapsed = time.perf_counter() - started
        print(
            f"pairs={pairs} bundle={bundle_rows} seconds={elapsed:.3f} "
            f"rows={len(board['rows'])} unexplained={board['unexplained']}"
        )


if __name__ == "__main__":
    main()
