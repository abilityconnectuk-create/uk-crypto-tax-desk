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
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from synthetic_koinly import koinly_files  # noqa: E402  # pylint: disable=wrong-import-position

from bittytax.web.filing import readiness  # noqa: E402  # pylint: disable=wrong-import-position
from bittytax.web.store import Desk  # noqa: E402  # pylint: disable=wrong-import-position


def main() -> None:
    parser = argparse.ArgumentParser(description="Profile the desk on made-up data.")
    parser.add_argument("--rows", type=int, default=4000)
    parser.add_argument("--files", type=int, default=5)
    parser.add_argument("--year", type=int, default=2024)
    parser.add_argument("--profile", action="store_true")
    args = parser.parse_args()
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


def _import_all(desk: Desk, files: list) -> None:
    for name, payload in files:
        desk.import_bytes(name, payload, "profile")


def _stats(profiler: cProfile.Profile, label: str) -> None:
    print(f"--- {label} ---")
    stats = pstats.Stats(profiler)
    stats.sort_stats("cumulative")
    stats.print_stats(25)


if __name__ == "__main__":
    main()
