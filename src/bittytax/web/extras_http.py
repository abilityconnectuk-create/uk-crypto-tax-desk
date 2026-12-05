# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
# pylint: disable=protected-access
"""Pages added on 5 Dec 2026: years at a glance, what changed, decisions log, reminders, drill-down.

None of them changes a record or a tax treatment. They read what the desk already holds.
Reminders are in-app only: nothing is sent anywhere.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Mapping
from urllib.parse import parse_qs, urlparse

from . import DEFAULT_TAX_YEAR, calc_jobs
from .box_inputs import load_rtt
from .changes import year_changes
from .drill import asset_rows, by_asset, by_rule, reconcile
from .engine_run import supported_years
from .errors import DeskError
from .events import read_events
from .koinly_mirror import basis_name
from .koinly_reports import figures as mirror_figures
from .koinly_reports import mirror_data
from .losses import claim_deadline
from .nav import groups as nav_groups
from .report_files import bundle_figures, load_bundle, period_bounds
from .reports_desk import filing_deadline, snapshots
from .rules import load_rules

PATHS = ("/years", "/changes", "/decisions", "/reminders", "/drill")
_SOON_DAYS = 60


def dispatch(handler: Any, desk: Any, method: str, path: str) -> bool:
    """True when this module answered the request."""
    if method != "GET" or path not in PATHS:
        return False
    query = parse_qs(urlparse(handler.path).query)
    pages = {
        "/years": _years,
        "/changes": _changes,
        "/decisions": _decisions,
        "/reminders": _reminders,
        "/drill": _drill,
    }
    pages[path](handler, desk, query)
    return True


def chrome(desk: Any, context: Dict[str, Any], hidden: List[str]) -> None:
    """Sidebar groups, the basis badge and the reminder banner for every page."""
    context["nav_groups"] = nav_groups(hidden, str(context.get("section") or ""))
    try:
        context["basis_badge"] = basis_name(desk.root, int(context.get("tax_year") or 0))
    except (TypeError, ValueError):
        context["basis_badge"] = ""
    soon = [item for item in reminders(date.today()) if item["state"] == "soon"]
    context["reminder_banner"] = soon[0] if soon else None


def _year(query: Mapping[str, List[str]]) -> int:
    text = (query.get("tax_year") or [""])[0].strip()
    if not text:
        return DEFAULT_TAX_YEAR
    if not text.isdigit() or int(text) not in {item["year"] for item in supported_years()}:
        raise DeskError("That tax year is not one the calculator supports.")
    return int(text)


def _years(handler: Any, desk: Any, query: Mapping[str, List[str]]) -> None:
    del query
    shots = snapshots(desk.root)
    rtt = load_rtt(desk.root)
    cards = []
    for item in reversed(supported_years()):
        year = int(item["year"])
        done = [shot for shot in shots if int(shot.get("tax_year") or 0) == year]
        last = done[-1] if done else None
        cards.append(
            {
                "year": year,
                "label": item["label"],
                "basis": basis_name(desk.root, year),
                "marked_at": str(last.get("marked_at") or "") if last else "",
                "figures": dict(last.get("figures") or {}) if last else {},
                "health": desk.peek_health_count(year),
                "rtt": (rtt.get(str(year)) or {}).get("filed", ""),
                "deadline": filing_deadline(year),
            }
        )
    handler._page("years.html", "Years at a glance", section="years", cards=cards)


def current_figures(desk: Any, year: int) -> Dict[str, str]:
    """The figures Mark as done would store now for this tax year."""
    mirror = mirror_data(desk.root, year)
    if mirror is not None:
        return dict(mirror_figures(mirror))
    start, end = period_bounds(year)
    return dict(bundle_figures(load_bundle(desk, start, end, year)))


def _changes(handler: Any, desk: Any, query: Mapping[str, List[str]]) -> None:
    year = _year(query)

    def render(current: Any) -> None:
        view = year_changes(year, snapshots(desk.root), current, read_events(desk.root))
        handler._page("changes.html", "What changed", section="changes", tax_year=year, view=view)

    calc_jobs.serve(
        handler,
        desk,
        "changes",
        year,
        lambda: current_figures(desk, year),
        render,
        title="What changed",
        section="changes",
    )


def decisions() -> List[Dict[str, str]]:
    """Every rule entry with ``decided_by``, from each year's rules file, newest year first."""
    found: List[Dict[str, str]] = []
    for item in reversed(supported_years()):
        year = int(item["year"])
        _walk(load_rules(year) or {}, [], item["label"], found)
    return found


def _walk(node: Any, trail: List[str], label: str, found: List[Dict[str, str]]) -> None:
    if isinstance(node, dict):
        if node.get("decided_by"):
            found.append(
                {
                    "year": label,
                    "rule": ".".join(trail),
                    "decided_by": str(node.get("decided_by") or ""),
                    "decided": str(node.get("decided") or ""),
                    "words": " ".join(str(node.get("words") or "").split()),
                    "confirmed": "yes" if node.get("confirmed") else "no",
                }
            )
        for key, value in node.items():
            _walk(value, trail + [str(key)], label, found)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            _walk(value, trail + [str(index)], label, found)


def _decisions(handler: Any, desk: Any, query: Mapping[str, List[str]]) -> None:
    del desk, query
    handler._page("decisions.html", "Decisions log", section="decisions", rows=decisions())


def reminders(today: date) -> List[Dict[str, str]]:
    """Filing and loss-claim dates for each supported year. In-app only."""
    found = []
    for item in supported_years():
        year = int(item["year"])
        filing = date(year + 1, 1, 31)
        found.append(_reminder(f"{item['label']} Self Assessment online return", filing, today))
        claim = date.fromisoformat(claim_deadline(year))
        found.append(_reminder(f"{item['label']} capital loss claim (if any)", claim, today))
    found.sort(key=lambda row: row["date"])
    return found


def _reminder(what: str, when: date, today: date) -> Dict[str, str]:
    days = (when - today).days
    state = "past" if days < 0 else "soon" if days <= _SOON_DAYS else "later"
    return {
        "what": what,
        "date": when.isoformat(),
        "label": f"{when.day} {when.strftime('%B %Y')}",
        "days": str(days),
        "state": state,
    }


def _reminders(handler: Any, desk: Any, query: Mapping[str, List[str]]) -> None:
    del desk, query
    rows = [row for row in reminders(date.today()) if row["state"] != "past"]
    handler._page("reminders.html", "Reminders", section="reminders", rows=rows)


def _drill(handler: Any, desk: Any, query: Mapping[str, List[str]]) -> None:
    year = _year(query)
    asset = (query.get("asset") or [""])[0].strip()

    def load() -> Dict[str, Any]:
        mirror = mirror_data(desk.root, year)
        if mirror is not None:
            total = str(mirror_figures(mirror).get("capital_gains") or "")
            return {
                "rows": list(mirror["drill"]),
                "total": total,
                "exact": str(mirror["capital_exact"]),
                "basis": "Koinly-matching",
            }
        start, end = period_bounds(year)
        bundle = load_bundle(desk, start, end, year)
        total = bundle_figures(bundle)["capital_gains"]
        rows = list(bundle["disposals"])
        return {"rows": rows, "total": total, "exact": "", "basis": "Desk engine"}

    def render(found: Any) -> None:
        rows = found["rows"]
        view: Dict[str, Any] = {
            "basis": found["basis"],
            "assets": by_asset(rows),
            "rules": by_rule(rows),
            "check": reconcile(rows, found["total"], found["exact"]),
            "adjustment_rows": [row for row in rows if row.get("kind") == "adjustment"],
            "asset": asset,
            "asset_rows": asset_rows(rows, asset) if asset else [],
        }
        handler._page("drill.html", "Drill-down", section="drill", tax_year=year, view=view)

    calc_jobs.serve(handler, desk, "drill", year, load, render, title="Drill-down", section="drill")
