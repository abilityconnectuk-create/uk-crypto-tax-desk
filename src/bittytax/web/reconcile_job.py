# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Monthly read-only Koinly reconcile: ``python -m bittytax.web.reconcile_job --month YYYY-MM``.

Mark downloads the Koinly CSVs himself and drops them into
``~/uk-crypto-tax-desk-imports/koinly/<YYYY-MM>/<ending year>/`` as ``summary.csv`` (capital gains
summary) and ``complete.csv`` (complete tax report). There is no Koinly login and nothing is
written to Koinly. This is a command, not a scheduler.

For each year found, the report lists:

* desk against Koinly, for desk-engine years only (a Koinly-matching year's figures come from
  Koinly already, and its pack is in another currency);
* Koinly this month against the last report that had that year, so changes made in Koinly show.

The desk is read from a copy of the data folder, so the live files are never written. The report
(Markdown and JSON) goes to ``--out`` (default ``~/uk-crypto-tax-desk-imports/reports``), which
must be outside this repository.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

from .errors import DeskError
from .koinly_mirror import enabled as mirror_enabled
from .koinly_reconcile import METRICS, desk_metrics, koinly_metrics, reconcile

IMPORTS = Path.home() / "uk-crypto-tax-desk-imports"
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_REPO = Path(__file__).resolve().parents[3]
DeskMetrics = Callable[[int], Mapping[str, Decimal]]


def month_folder(imports: Path, month: str) -> Path:
    if not _MONTH.match(month):
        raise DeskError("Give the month as YYYY-MM.")
    return imports / "koinly" / month


def found_years(folder: Path) -> List[int]:
    """Ending years with at least one Koinly file in this month's folder."""
    if not folder.is_dir():
        return []
    years = []
    for child in sorted(folder.iterdir()):
        if child.is_dir() and child.name.isdigit() and len(child.name) == 4:
            if (child / "summary.csv").is_file() or (child / "complete.csv").is_file():
                years.append(int(child.name))
    return years


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig") if path.is_file() else ""


def koinly_for(folder: Path, year: int) -> Dict[str, Optional[Decimal]]:
    """Koinly figures for one year. Files that cannot be read fail loudly, never partly."""
    base = folder / str(year)
    figures = koinly_metrics(_read(base / "summary.csv"), _read(base / "complete.csv"))
    if all(value is None for value in figures.values()):
        raise DeskError(
            f"The Koinly files for {year} have no rows the desk can read. "
            "Check that they are the capital gains summary and complete tax report CSVs."
        )
    return figures


def previous_report(out: Path, month: str, year: int) -> Optional[Dict[str, Any]]:
    """The latest earlier report that has this year."""
    for path in sorted(out.glob("koinly-reconcile-*.json"), reverse=True):
        label = path.stem.replace("koinly-reconcile-", "")
        if label >= month:
            continue
        loaded = json.loads(path.read_text(encoding="utf-8"))
        entry = (loaded.get("years") or {}).get(str(year))
        if entry:
            return {"month": label, "koinly": entry.get("koinly") or {}}
    return None


def build(
    month: str,
    imports: Path,
    out: Path,
    desk_figures: Optional[DeskMetrics],
    tolerance: Decimal = Decimal("1"),
) -> Dict[str, Any]:
    """The month's report as a dict. ``desk_figures`` is None when there is no desk to read."""
    folder = month_folder(imports, month)
    years = found_years(folder)
    report: Dict[str, Any] = {"month": month, "folder": str(folder), "years": {}}
    if not years:
        report["note"] = "No new Koinly export: nothing was dropped into this month's folder."
        return report
    for year in years:
        koinly = koinly_for(folder, year)
        entry: Dict[str, Any] = {"koinly": {k: _show(v) for k, v in koinly.items()}}
        if mirror_enabled(year):
            entry["desk"] = "Koinly-matching year: compared with last month's Koinly only."
        elif desk_figures is not None:
            entry["desk"] = reconcile(desk_figures(year), koinly, tolerance)
        else:
            entry["desk"] = "Not compared: no desk data folder."
        entry["since"] = _since(previous_report(out, month, year), koinly)
        report["years"][str(year)] = entry
    return report


def _since(previous: Optional[Mapping[str, Any]], koinly: Mapping[str, Optional[Decimal]]) -> Any:
    if previous is None:
        return "No earlier report for this year."
    changes = []
    for metric in METRICS:
        before = previous["koinly"].get(metric)
        now = _show(koinly.get(metric))
        if before != now:
            changes.append({"metric": metric, "before": before, "now": now})
    return {"month": previous["month"], "changes": changes}


def _show(value: Optional[Decimal]) -> Optional[str]:
    return None if value is None else f"{value.quantize(Decimal('0.01'))}"


def markdown(report: Mapping[str, Any]) -> str:
    """The report as short Markdown."""
    lines = [
        f"# Koinly reconcile {report['month']}",
        "",
        "Read-only. Nothing was written to Koinly.",
    ]
    if report.get("note"):
        lines += ["", str(report["note"])]
    for year, entry in report["years"].items():
        lines += ["", f"## Tax year ending {year}", ""]
        desk = entry["desk"]
        if isinstance(desk, str):
            lines.append(desk)
        else:
            lines.append("| Figure | Desk | Koinly | Difference | Unexplained |")
            lines.append("|---|---|---|---|---|")
            for row in desk["rows"]:
                flag = "yes" if row.get("unexplained") else "no"
                lines.append(
                    f"| {row['metric']} | {row.get('desk')} | {row.get('koinly')} | "
                    f"{row.get('difference', '')} | {flag} |"
                )
        since = entry["since"]
        if isinstance(since, str):
            lines += ["", since]
        elif not since["changes"]:
            lines += ["", f"No change in Koinly since {since['month']}."]
        else:
            lines += ["", f"Changed in Koinly since {since['month']}:"]
            for change in since["changes"]:
                lines.append(f"- {change['metric']}: {change['before']} -> {change['now']}")
    return "\n".join(lines) + "\n"


def write(report: Mapping[str, Any], out: Path) -> List[Path]:
    """Write the Markdown and JSON reports. ``out`` must be outside the repository."""
    target = out.resolve()
    if target == _REPO or _REPO in target.parents:
        raise DeskError("Write the reconcile report outside the repository.")
    target.mkdir(parents=True, exist_ok=True)
    stem = target / f"koinly-reconcile-{report['month']}"
    paths = [stem.with_suffix(".md"), stem.with_suffix(".json")]
    paths[0].write_text(markdown(report), encoding="utf-8")
    paths[1].write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return paths


def _desk_on_copy(data_dir: Path, work: Path) -> DeskMetrics:
    """Desk figures read from a copy of the data folder, so live files are never written."""
    from .store import Desk  # pylint: disable=import-outside-toplevel

    shutil.copytree(data_dir, work, ignore=shutil.ignore_patterns("healthcheck"))
    desk = Desk(work)
    return lambda year: desk_metrics(desk.report(year))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Read-only monthly Koinly reconcile.")
    parser.add_argument("--month", required=True, help="YYYY-MM")
    parser.add_argument("--imports", default=str(IMPORTS))
    parser.add_argument("--data-dir", default=str(Path.home() / ".uk-crypto-tax-desk"))
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)
    imports = Path(args.imports).expanduser()
    out = Path(args.out).expanduser() if args.out else imports / "reports"
    data_dir = Path(args.data_dir).expanduser()
    try:
        with tempfile.TemporaryDirectory() as scratch:
            figures = _desk_on_copy(data_dir, Path(scratch) / "desk") if data_dir.is_dir() else None
            report = build(args.month, imports, out, figures)
        paths = write(report, out)
    except DeskError as exc:
        print(f"reconcile stopped: {exc}")
        return 2
    print(f"reconcile {args.month}: {len(report['years'])} year(s), report {paths[0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
