# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Helpers for reporting what changed since the last tax snapshot."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Mapping, Optional, Sequence


def _parse_decimal(text: str) -> Optional[Decimal]:
    """Parse a figure string, returning None when empty or unreadable."""
    cleaned = text.replace(",", "").replace("£", "").strip()
    if not cleaned:
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def _norm_stamp(stamp: str) -> str:
    """Normalise a UTC timestamp to YYYY-MM-DDTHH:MM:SSZ form."""
    stamp = stamp.strip()
    if not stamp:
        return ""
    return stamp[:19] + "Z"


def latest_snapshot(snapshots: Sequence[Mapping[str, Any]], year: int) -> Optional[Dict[str, Any]]:
    """Return the last completed snapshot for the given tax year, if any."""
    for item in reversed(list(snapshots)):
        if item.get("status") == "done" and int(item["tax_year"]) == year:
            return dict(item)
    return None


def figure_changes(before: Mapping[str, str], now: Mapping[str, str]) -> List[Dict[str, str]]:
    """Compare two figure sets, listing only figures whose values differ."""
    changes: List[Dict[str, str]] = []
    for key in sorted(set(before) | set(now)):
        before_text = str(before.get(key, ""))
        now_text = str(now.get(key, ""))
        before_value = _parse_decimal(before_text)
        now_value = _parse_decimal(now_text)
        if before_value is not None and now_value is not None:
            if before_value == now_value:
                continue
            difference = str((now_value - before_value).quantize(Decimal("0.01")))
        else:
            if before_text == now_text:
                continue
            difference = ""
        changes.append(
            {
                "figure": key,
                "before": before_text,
                "now": now_text,
                "difference": difference,
            }
        )
    return changes


def events_since(
    events: Sequence[Mapping[str, Any]], since_utc: str, limit: int = 50
) -> List[Dict[str, str]]:
    """Return events newer than the given UTC stamp, newest first, up to limit."""
    since = _norm_stamp(since_utc)
    rows: List[Dict[str, str]] = [
        {
            "at": _norm_stamp(str(event["at"])),
            "kind": str(event["kind"]),
            "summary": str(event["summary"]),
            "who": str(event["who"]),
        }
        for event in events
        if _norm_stamp(str(event["at"])) > since
    ]
    rows.sort(key=lambda row: row["at"], reverse=True)
    return rows[:limit]


def local_to_utc(marked_at: str, zone: str = "Europe/London") -> str:
    """Convert a local (or aware) ISO timestamp to a UTC Z-suffixed stamp."""
    moment = datetime.fromisoformat(marked_at)
    if moment.tzinfo is None:
        try:
            from zoneinfo import ZoneInfo  # pylint: disable=import-outside-toplevel
        except ImportError:
            moment = moment.replace(tzinfo=timezone.utc)
        else:
            moment = moment.replace(tzinfo=ZoneInfo(zone))
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def year_changes(
    year: int,
    snapshots: Sequence[Mapping[str, Any]],
    current: Optional[Mapping[str, str]],
    events: Sequence[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Summarise figure and event changes for a tax year against its snapshot."""
    snapshot = latest_snapshot(snapshots, year)
    if snapshot is None:
        status = "no snapshot"
        figures: List[Dict[str, str]] = []
        year_events = events_since(events, "", limit=20)
    else:
        marked = str(snapshot.get("marked_at", ""))
        since = local_to_utc(marked) if marked else ""
        if current is None:
            status = "not calculated"
            figures = []
        else:
            figures = figure_changes(snapshot["figures"], current)
            status = "changed" if figures else "unchanged"
        year_events = events_since(events, since)
    return {
        "year": year,
        "snapshot": snapshot,
        "figures": figures,
        "events": year_events,
        "status": status,
    }
