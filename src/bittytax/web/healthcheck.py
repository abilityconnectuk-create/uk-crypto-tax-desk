# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""In-process desk health check.

Runs a short sequence of checks per tax year, records progress in a state file
after every step so that the run can resume after an interruption, and proves
that the three live data files are byte-identical before and after the run.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

__all__ = [
    "LIVE_FILES",
    "Context",
    "Step",
    "file_stats",
    "steps_for",
    "run",
    "main",
]

LIVE_FILES = ("ledger.json", "effective-records.csv", "reclassifications.jsonl")

# Left out of the working copy: stored uploads and backups are never read by the checks, and
# can be most of the data folder. The report cache is copied, so a matching digest is reused.
NOT_COPIED = frozenset({"raw", "backups", "backup.key", "healthcheck", "calc-cache"})


def default_state_dir() -> Path:
    """A folder outside the data folder, kept between runs so ``--resume`` can find it."""
    return Path(tempfile.gettempdir()) / "uk-crypto-tax-desk-healthcheck"


StateDict = Dict[str, Any]
ResultDict = Dict[str, Any]


def file_stats(root: Path) -> Dict[str, Dict[str, Any]]:
    """Return the size and sha256 of each live file under ``root``.

    A missing file is reported as ``{"size": -1, "sha256": ""}``.
    """
    stats: Dict[str, Dict[str, Any]] = {}
    for name in LIVE_FILES:
        path = root / name
        if path.is_file():
            data = path.read_bytes()
            stats[name] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}
        else:
            stats[name] = {"size": -1, "sha256": ""}
    return stats


@dataclass
class Context:
    """Per-year context shared by every step of one run.

    Holds the working root, a lazily created desk, the tax year and a cache so
    that the report, bundle and mirror are each computed at most once per run.
    """

    root: Path
    year: int
    desk: Any = None
    cache: Dict[str, Any] = field(default_factory=dict)

    def get_desk(self) -> Any:
        """Create the desk on first use."""
        if self.desk is None:
            from bittytax.web.store import Desk  # pylint: disable=import-outside-toplevel

            self.desk = Desk(self.root)
        return self.desk

    def report(self) -> Any:
        """Return the cached report for the year, computing it once."""
        if "report" not in self.cache:
            self.cache["report"] = self.get_desk().report(self.year)
        return self.cache["report"]

    def mirror(self) -> Optional[Dict[str, Any]]:
        """Return the cached mirror data (None for a desk-engine year)."""
        if "mirror" not in self.cache:
            from bittytax.web.koinly_reports import (  # pylint: disable=import-outside-toplevel
                mirror_data,
            )

            self.cache["mirror"] = mirror_data(self.root, self.year)
        return self.cache["mirror"]

    def bundle(self) -> Any:
        """Return the cached report bundle, building it once."""
        if "bundle" not in self.cache:
            from bittytax.web.report_files import (  # pylint: disable=import-outside-toplevel
                load_bundle,
                period_bounds,
                with_mirror,
            )

            start, end = period_bounds(self.year)
            self.cache["bundle"] = with_mirror(
                load_bundle(self.get_desk(), start, end, self.year, report=self.report()),
                self.root,
            )
        return self.cache["bundle"]


@dataclass
class Step:
    """A single named check; ``run`` returns a JSON-able result dict."""

    key: str
    run: Callable[[Context], ResultDict]


def _step_report(ctx: Context) -> ResultDict:
    """Run (or fetch) the year report and record its timing and integrity flag."""
    report = ctx.report()
    result: ResultDict = {"ok": True}
    if isinstance(report, dict):
        if "seconds" in report:
            result["engine_seconds"] = report["seconds"]
        if "integrity" in report:
            result["integrity"] = report["integrity"]
    return result


def _step_health(ctx: Context) -> ResultDict:
    """Record the desk health total for the year."""
    total = ctx.get_desk().health(ctx.year)["total"]
    return {"ok": True, "total": total}


def _step_mirror(ctx: Context) -> ResultDict:
    """Record the mirror figures, or flag the year as desk-engine based."""
    mirror = ctx.mirror()
    if mirror is None:
        return {"ok": True, "basis": "engine"}
    from bittytax.web.koinly_reports import (  # pylint: disable=import-outside-toplevel
        figures,
        income_total,
    )

    return {
        "ok": True,
        "basis": "mirror",
        "figures": figures(mirror),
        "income_total": income_total(mirror),
    }


def _step_bundle(ctx: Context) -> ResultDict:
    """Build the report bundle once for the year."""
    ctx.bundle()
    return {"ok": True}


def _step_downloads(ctx: Context) -> ResultDict:
    """Render the three downloads and check their shape against the mirror."""
    from bittytax.web.report_files import (  # pylint: disable=import-outside-toplevel
        render_download,
    )

    bundle = ctx.bundle()
    gains_csv = render_download("capital-gains", "csv", bundle)
    income_csv = render_download("income", "csv", bundle)
    summary_pdf = render_download("hmrc-summary", "pdf", bundle)
    result: ResultDict = {
        "ok": True,
        "capital_gains_csv_bytes": len(gains_csv),
        "income_csv_bytes": len(income_csv),
        "hmrc_summary_pdf_bytes": len(summary_pdf),
        "pdf_magic": summary_pdf.startswith(b"%PDF"),
    }
    mirror = ctx.mirror()
    if mirror is not None:
        text = gains_csv.decode("utf-8", errors="replace")
        boxes = mirror.get("boxes", {})
        checks: List[bool] = []
        for box in ("13.2", "13.3", "13.4", "13.5"):
            value = str(boxes.get(box, ""))
            hit = bool(value) and value in text
            result["box_" + box] = hit
            checks.append(hit)
        result["ok"] = bool(result["pdf_magic"] and all(checks))
    else:
        result["ok"] = bool(result["pdf_magic"])
    return result


def _step_ready(ctx: Context) -> ResultDict:
    """Check the filing readiness against the mirror for mirror years."""
    from bittytax.web.filing import readiness  # pylint: disable=import-outside-toplevel
    from bittytax.web.koinly_reports import (  # pylint: disable=import-outside-toplevel
        income_total,
    )

    filing = readiness(ctx.get_desk(), ctx.year)
    result: ResultDict = {"ok": True, "basis": filing.get("basis", "engine")}
    mirror = ctx.mirror()
    if mirror is not None:
        result["sa108_matches"] = filing.get("sa108") == mirror.get("boxes")
        result["box_17_matches"] = filing.get("box_17") == income_total(mirror)
        result["ok"] = bool(result["sa108_matches"] and result["box_17_matches"])
    return result


def steps_for(year: int) -> List[Step]:
    """Return the ordered steps for one tax year."""
    del year  # The steps read the year from the shared context.
    return [
        Step("report", _step_report),
        Step("health", _step_health),
        Step("mirror", _step_mirror),
        Step("bundle", _step_bundle),
        Step("downloads", _step_downloads),
        Step("ready", _step_ready),
    ]


def _write_state(state_path: Path, state: StateDict) -> None:
    """Write the state file atomically (a temporary file, then a rename)."""
    tmp = state_path.with_name(state_path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, state_path)


def run(  # pylint: disable=too-many-arguments,too-many-locals
    live_root: Path,
    years: Sequence[int],
    state_dir: Path,
    resume: bool = False,
    use_copy: bool = True,
    clock: Callable[[], float] = time.monotonic,
    step_factory: Callable[[int], List[Step]] = steps_for,
) -> StateDict:
    """Run every step for every year and return the final state dict.

    Progress is written to ``<state_dir>/state.json`` after every step.  A
    step that raises or returns ``ok`` False is recorded under ``"failed"``
    and never under ``"done"``.  With ``resume`` set, steps already recorded
    as done are skipped and the stored ``"live_before"`` stats are kept.
    """
    state_dir.mkdir(parents=True, exist_ok=True)
    state_path = state_dir / "state.json"
    started_at = datetime.now(timezone.utc).isoformat()
    state: StateDict = {
        "started": started_at,
        "years": list(years),
        "live_before": {},
        "done": {},
        "failed": {},
    }
    if resume and state_path.is_file():
        previous = json.loads(state_path.read_text(encoding="utf-8"))
        state["started"] = previous.get("started", started_at)
        if previous.get("live_before"):
            state["live_before"] = previous["live_before"]
        state["done"] = previous.get("done", {})
        state["failed"] = previous.get("failed", {})
    if not state["live_before"]:
        state["live_before"] = file_stats(live_root)

    work = state_dir / "work"
    if use_copy:
        if not (resume and work.is_dir()):
            shutil.rmtree(work, ignore_errors=True)
            copy_needed(live_root, work, state_dir)
        run_root: Path = work
    else:
        run_root = live_root

    started = clock()
    shared: Dict[str, Any] = {}
    for year in years:
        ctx = Context(root=run_root, year=year, desk=shared.get("desk"))
        for step in step_factory(year):
            key = f"{year}:{step.key}"
            if resume and key in state["done"]:
                continue
            step_started = clock()
            try:
                result = dict(step.run(ctx))
            except Exception as exc:  # pylint: disable=broad-except
                state["failed"][key] = {
                    "ok": False,
                    "error": str(exc),
                    "seconds": round(clock() - step_started, 3),
                }
            else:
                result["seconds"] = round(clock() - step_started, 3)
                if result.get("ok"):
                    state["done"][key] = result
                    state["failed"].pop(key, None)
                else:
                    state["failed"][key] = result
            shared["desk"] = ctx.desk
            _write_state(state_path, state)
            _say(key, state)
            if key in state["failed"]:
                break  # later steps of this year depend on this one
    state["live_after"] = file_stats(live_root)
    state["live_unchanged"] = state["live_after"] == state["live_before"]
    state["seconds"] = round(clock() - started, 3)
    state["ok"] = not state["failed"] and state["live_unchanged"]
    _write_state(state_path, state)
    if use_copy and state["ok"]:
        shutil.rmtree(work, ignore_errors=True)
    return state


def copy_needed(live_root: Path, work: Path, state_dir: Path) -> None:
    """Copy the data folder without the parts in ``NOT_COPIED`` or the check's own folder."""
    inside = state_dir.resolve()
    work.mkdir(parents=True)
    for entry in sorted(live_root.iterdir()):
        if entry.name in NOT_COPIED or entry.resolve() == inside:
            continue
        target = work / entry.name
        if entry.is_dir():
            shutil.copytree(entry, target, ignore=_skip(inside))
        elif entry.is_file():
            shutil.copy2(entry, target)


def _skip(inside: Path) -> Callable[[str, List[str]], List[str]]:
    """Leave the check's own folder out when it sits inside a copied folder."""

    def ignore(folder: str, names: List[str]) -> List[str]:
        return [name for name in names if (Path(folder) / name).resolve() == inside]

    return ignore


def _say(key: str, state: StateDict) -> None:
    result = state["done"].get(key) or state["failed"].get(key) or {}
    word = "ok" if key in state["done"] else "FAILED"
    print(f"{key.replace(':', ' ')} {word} {result.get('seconds', 0)}s", flush=True)


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Command line: ``python -m bittytax.web.healthcheck [--resume] [--in-place]``."""
    parser = argparse.ArgumentParser(description="Desk health check that can resume.")
    parser.add_argument("--data-dir", default=str(Path.home() / ".uk-crypto-tax-desk"))
    parser.add_argument("--years", default="2025,2026,2027")
    parser.add_argument("--state-dir", default="")
    parser.add_argument("--resume", action="store_true")
    parser.add_argument(
        "--in-place", action="store_true", help="Run on the live folder, not a copy."
    )
    args = parser.parse_args(argv)
    root = Path(args.data_dir).expanduser()
    state_dir = Path(args.state_dir).expanduser() if args.state_dir else default_state_dir()
    years = [int(part) for part in args.years.split(",") if part.strip()]
    state = run(
        root,
        years,
        state_dir,
        resume=args.resume,
        use_copy=not args.in_place,
        step_factory=steps_for,
    )
    print(
        f"health check {'ok' if state['ok'] else 'FAILED'}: {len(state['done'])} steps done, "
        f"{len(state['failed'])} failed, live files "
        f"{'unchanged' if state['live_unchanged'] else 'CHANGED'}, {state['seconds']}s"
    )
    return 0 if state["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
