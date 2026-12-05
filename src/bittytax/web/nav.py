# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""The sidebar's "more pages" links, in four groups, with the optional pages Mark can hide."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Tuple

# (path, section, label, icon). Sections match the ``section`` each page renders with.
Link = Tuple[str, str, str, str]

GROUPS: Tuple[Tuple[str, Tuple[Link, ...]], ...] = (
    (
        "Tax year",
        (
            ("/years", "years", "Years at a glance", "report"),
            ("/ready", "ready", "Ready to file", "check"),
            ("/reminders", "reminders", "Reminders", "calendar"),
            ("/plan", "plan", "Planning", "plan"),
            ("/losses", "losses", "Losses", "report"),
            ("/income", "income", "Income", "report"),
            ("/futures", "futures", "Futures", "report"),
            ("/harvest", "harvest", "Harvest", "plan"),
            ("/enquiry", "enquiry", "Enquiry", "report"),
        ),
    ),
    (
        "Data in",
        (
            ("/import", "import", "Imports", "list"),
            ("/exchanges", "exchanges", "Exchange check", "check"),
            ("/sync", "sync", "Sync", "wallet"),
            ("/prices", "prices", "Prices", "report"),
            ("/spam", "spam", "Spam filter", "health"),
            ("/nfts", "nfts", "NFTs", "list"),
            ("/defi", "defi", "DeFi", "report"),
            ("/allocations", "allocations", "Allocations", "list"),
        ),
    ),
    (
        "Checks",
        (
            ("/health", "health", "Data health", "health"),
            ("/koinly", "koinly", "Koinly check", "check"),
            ("/changes", "changes", "What changed", "list"),
            ("/drill", "drill", "Drill-down", "report"),
            ("/review", "review", "Review", "list"),
            ("/queues", "queues", "Queues", "list"),
            ("/missing-cost", "missing-cost", "Missing cost", "health"),
            ("/matches", "matches", "Matches", "list"),
            ("/cost", "cost", "Cost basis", "report"),
        ),
    ),
    (
        "Desk admin",
        (
            ("/rules", "rules", "Rules", "settings"),
            ("/decisions", "decisions", "Decisions log", "check"),
            ("/audit", "audit", "Audit and backup", "list"),
            ("/update", "update", "Update", "settings"),
            ("/about", "about", "About", "check"),
        ),
    ),
)

# Pages Mark may hide in Settings, Display. Hidden pages still open from a direct link.
HIDEABLE: Tuple[Tuple[str, str], ...] = (
    ("nfts", "NFTs"),
    ("harvest", "Harvest"),
    ("spam", "Spam filter"),
    ("allocations", "Allocations"),
    ("sync", "Sync"),
)
_ALIASES = {"import": ("import", "import-add")}


def groups(hidden: Iterable[str], section: str) -> List[Dict[str, Any]]:
    """The groups to show. A hidden page still shows while it is the open page."""
    skip = {name for name in hidden if name in dict(HIDEABLE)}
    found = []
    for title, links in GROUPS:
        shown = [
            {
                "href": path,
                "section": name,
                "label": label,
                "icon": icon,
                "current": section in _ALIASES.get(name, (name,)),
            }
            for path, name, label, icon in links
            if name not in skip or section == name
        ]
        if shown:
            found.append({"title": title, "links": shown})
    return found


def clean_hidden(values: Iterable[str]) -> List[str]:
    """Only the pages that may be hidden, in a fixed order."""
    chosen = set(values)
    return [name for name, _label in HIDEABLE if name in chosen]
