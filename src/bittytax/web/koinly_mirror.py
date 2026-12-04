# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Koinly-mirror basis for the tax years Mark signed off in Koinly (2024-25 and 2025-26).

The mirror takes the row results from Koinly as they are: its type, tag, value and gain per row,
in US dollars, from the Koinly export pack in the local folder ``koinly-mirror/<year label>``
inside the desk data folder. It never changes desk records. Changes made in Koinly after the
export can be listed in ``adjustments.json`` in the same folder. Fields are in
``docs/bridge-files.md``. Off for every other year.
"""

from __future__ import annotations

import csv
import io
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

MIRROR_YEARS = (2025, 2026)
MIRROR_DIR = "koinly-mirror"
ADJUSTMENTS = "adjustments.json"
TILE_KEYS = ("capital_gains", "income", "costs", "other_gains", "gifts")
_COST_TAGS = {"cost", "other fee"}
_GIFT_TAGS = {"gift", "donation", "lost", "stolen"}
_INCOME_TAGS = {"reward", "lending interest", "airdrop", "other income", "mining", "salary"}
_HEADER_HINTS = {"Date", "Type", "Tag", "Gain / loss", "Value (USD)", "Net Value (USD)"}
_SUFFIXES = {
    "history": "transaction_history.csv",
    "gains": "capital_gains_report.csv",
    "income": "income_report.csv",
}


def enabled(year: int) -> bool:
    """True for the two years signed off in Koinly; off for 2026-27 and later."""
    return year in MIRROR_YEARS


def read_report(path: Path) -> List[Dict[str, str]]:
    """Rows of a Koinly CSV export, skipping its title line."""
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    start = next(
        (index for index, line in enumerate(lines) if _HEADER_HINTS & set(_cells(line))),
        None,
    )
    if start is None:
        return []
    return list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))


def find_files(folder: Path) -> Dict[str, Optional[Path]]:
    """The newest file in the folder for each report, matched by its name ending."""
    found: Dict[str, Optional[Path]] = {key: None for key in _SUFFIXES}
    if not folder.is_dir():
        return found
    for key, suffix in _SUFFIXES.items():
        matches = sorted(path for path in folder.iterdir() if path.name.endswith(suffix))
        found[key] = matches[-1] if matches else None
    return found


def mirror_tiles(
    history: Sequence[Mapping[str, str]],
    gains: Sequence[Mapping[str, str]],
    income: Optional[Sequence[Mapping[str, str]]],
    adjustments: Sequence[Mapping[str, Any]] = (),
) -> Dict[str, Decimal]:
    """The five Koinly tiles in US dollars, as Koinly shows them.

    Capital gains is the gain total of the capital gains report, which includes the Koinly
    "External gain" rows when its "treat other gains as capital gains" setting is on; other
    gains are those rows on their own. Costs are rows tagged Cost or Other fee plus fees on
    transfers. Gifts are rows tagged Gift, Donation, Lost or Stolen.
    """
    tiles = {key: Decimal(0) for key in TILE_KEYS}
    for row in gains:
        gain = _dec(row.get("Gain / loss"))
        tiles["capital_gains"] += gain
        if "external gain" in str(row.get("Notes") or "").casefold():
            tiles["other_gains"] += gain
    if income is not None:
        tiles["income"] = sum((_dec(row.get("Value (USD)")) for row in income), Decimal(0))
    for row in history:
        tag = str(row.get("Tag") or "").strip().casefold()
        value = _dec(row.get("Net Value (USD)"))
        if income is None and tag in _INCOME_TAGS:
            tiles["income"] += value
        if tag in _COST_TAGS:
            tiles["costs"] += value
        if tag in _GIFT_TAGS:
            tiles["gifts"] += value
        if str(row.get("Type") or "").strip().casefold() == "transfer":
            tiles["costs"] += _dec(row.get("Fee Value (USD)"))
    for item in adjustments:
        amount = _dec(item.get("usd"))
        for key in item.get("tiles") or ():
            if key in tiles:
                tiles[key] += amount
    return tiles


def load_adjustments(folder: Path) -> Tuple[List[Dict[str, Any]], str]:
    path = folder / ADJUSTMENTS
    if not path.is_file():
        return [], ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], f"{ADJUSTMENTS} could not be read."
    items = data if isinstance(data, list) else []
    return [item for item in items if isinstance(item, dict)], ""


def mirror_values(root: Path, year: int, label: str) -> Optional[Dict[str, Any]]:
    """The mirror tiles in US dollars, or None when the mirror is off or its pack is missing.

    The result holds ``tiles`` (the five tiles), ``adjustments``, ``problem`` (a note when
    ``adjustments.json`` could not be read) and ``counts`` (rows read from each report).
    """
    if not enabled(year):
        return None
    files = find_files(Path(root) / MIRROR_DIR / label)
    if files["history"] is None or files["gains"] is None:
        return None
    adjustments, problem = load_adjustments(Path(root) / MIRROR_DIR / label)
    history = read_report(files["history"])
    gains = read_report(files["gains"])
    income = read_report(files["income"]) if files["income"] else None
    return {
        "tiles": mirror_tiles(history, gains, income, adjustments),
        "adjustments": adjustments,
        "problem": problem,
        "counts": {"history": len(history), "gains": len(gains)},
    }


def mirror_view(
    root: Path, year: int, label: str, koinly_usd: Mapping[str, Any], rate: Optional[Decimal]
) -> Dict[str, Any]:
    """The mirror beside the Koinly tiles as signed off, in US dollars and indicative pounds."""
    if not enabled(year):
        return {"enabled": False}
    values = mirror_values(root, year, label)
    if values is None:
        files = find_files(Path(root) / MIRROR_DIR / label)
        missing = [_SUFFIXES[key] for key in ("history", "gains") if files[key] is None]
        return {
            "enabled": True,
            "ready": False,
            "why": f"Koinly export not loaded in {MIRROR_DIR}/{label}: " + ", ".join(missing),
        }
    tiles = values["tiles"]
    rows = []
    for key in TILE_KEYS:
        signed = _dec_or_none(koinly_usd.get(key)) if isinstance(koinly_usd, Mapping) else None
        gap = signed - tiles[key] if signed is not None else None
        rows.append(
            {
                "key": key,
                "mirror_usd": _money(tiles[key], "US$"),
                "koinly_usd": _money(signed, "US$"),
                "gap_usd": _money(gap, "US$"),
                "mirror_gbp": _money(tiles[key] * rate, "\u00a3") if rate else "",
                "gap_gbp": _money(gap * rate, "\u00a3") if rate and gap is not None else "",
            }
        )
    return {
        "enabled": True,
        "ready": True,
        "why": values["problem"],
        "rows": rows,
        "counts": values["counts"],
        "adjustments": [
            {
                "label": str(item.get("label") or ""),
                "usd": _money(_dec(item.get("usd")), "US$"),
                "tiles": ", ".join(str(key) for key in item.get("tiles") or ()),
                "source": str(item.get("source") or ""),
            }
            for item in values["adjustments"]
        ],
    }


def _cells(line: str) -> List[str]:
    return [cell.strip() for cell in next(csv.reader([line]), [])]


def _dec(value: Any) -> Decimal:
    found = _dec_or_none(value)
    return found if found is not None else Decimal(0)


def _dec_or_none(value: Any) -> Optional[Decimal]:
    if value is None or str(value).strip() == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("$", ""))
    except InvalidOperation:
        return None


def _money(value: Optional[Decimal], unit: str) -> str:
    if value is None:
        return ""
    text = f"{unit}{abs(value):,.2f}"
    return f"-{text}" if value < 0 else text
