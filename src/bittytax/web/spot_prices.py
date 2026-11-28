# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Current GBP prices for the portfolio page.

The cache is read when a page is drawn. A new price is fetched only when
``refresh_current`` is called, which the desk does from the Refresh button.
Nothing here runs on a timer.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence, Union

from .desk_settings import load_settings
from .errors import DeskError
from .report_io import write_text

Quote = Callable[[str, str, str], Optional[Mapping[str, str]]]
_FILE = "current-prices.json"


def load_current(root: Union[Path, object]) -> Dict[str, Dict[str, str]]:
    """Cached current prices. A missing file is an empty cache, not a fetch."""
    path = _path(root)
    if not path.is_file():
        return {}
    try:
        loaded = json.loads(path.read_bytes().decode("utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    found: Dict[str, Dict[str, str]] = {}
    for asset, entry in loaded.items():
        if isinstance(entry, dict) and entry.get("price"):
            found[str(asset)] = {str(key): str(value) for key, value in entry.items()}
    return found


def refresh_current(
    root: Union[Path, object],
    assets: Sequence[str],
    today: date,
    quote: Optional[Quote] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Dict[str, str]]:
    """Fetch today's price, and the price one and seven days earlier, then store them.

    ``quote`` is the only network boundary. The default is the part 3 price service.
    """
    fetch = _default_quote if quote is None else quote
    order = list(load_settings(_path(root).parent)["source_order"])
    stamp = (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")
    day = today.isoformat()
    previous = (today - timedelta(days=1)).isoformat()
    week = (today - timedelta(days=7)).isoformat()
    stored: Dict[str, Dict[str, str]] = {}
    for asset in _unique(assets):
        current = _first(fetch, asset, day, order)
        if not current:
            continue
        older = _first(fetch, asset, previous, order) or {}
        weekly = _first(fetch, asset, week, order) or {}
        stored[asset] = {
            "price": current["price"],
            "source": current.get("source", ""),
            "label": current.get("label", current.get("source", "")),
            "at": stamp,
            "day": day,
            "price_24h": older.get("price", ""),
            "source_24h": older.get("source", ""),
            "price_7d": weekly.get("price", ""),
            "source_7d": weekly.get("source", ""),
        }
    write_text(_path(root), json.dumps(stored, indent=2, sort_keys=True) + "\n")
    return stored


def _default_quote(asset: str, day: str, source: str) -> Optional[Mapping[str, str]]:
    from .prices import quote_source  # pylint: disable=import-outside-toplevel

    return quote_source(asset, day, source)


def _first(quote: Quote, asset: str, day: str, order: Sequence[str]) -> Dict[str, str]:
    for source in order:
        try:
            found = quote(asset, day, source)
        except (OSError, ValueError, DeskError):
            continue
        if found and found.get("price"):
            return {
                "price": str(found["price"]),
                "source": str(found.get("source") or source),
                "label": str(found.get("label") or found.get("source") or source),
            }
    return {}


def _unique(assets: Sequence[str]) -> List[str]:
    found: List[str] = []
    for asset in assets:
        name = str(asset).strip()
        if name and name not in found:
            found.append(name)
    return found


def _path(root: Union[Path, object]) -> Path:
    base = root if isinstance(root, Path) else Path(getattr(root, "root"))
    return base / _FILE
