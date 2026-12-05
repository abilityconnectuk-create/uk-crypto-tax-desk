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

from .boe_daily import SOURCE, DailyRates, load_rates

MIRROR_YEARS = (2025, 2026)
MIRROR_DIR = "koinly-mirror"
ADJUSTMENTS = "adjustments.json"
TILE_KEYS = ("capital_gains", "income", "costs", "other_gains", "gifts")
COST_TAGS = {"cost", "other fee"}
GIFT_TAGS = {"gift", "donation", "lost", "stolen"}
INCOME_TAGS = {"reward", "lending interest", "airdrop", "other income", "mining", "salary"}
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
    rates: Optional[DailyRates] = None,
) -> Dict[str, Decimal]:
    """The five Koinly tiles, as Koinly shows them.

    Capital gains is the gain total of the capital gains report, which includes the Koinly
    "External gain" rows when its "treat other gains as capital gains" setting is on; other
    gains are those rows on their own. Costs are rows tagged Cost or Other fee plus fees on
    transfers. Gifts are rows tagged Gift, Donation, Lost or Stolen.

    In US dollars by default. With ``rates``, each row is converted to pounds at the Bank of
    England rate for its own date (sale date for the capital gains report) and then summed.
    """

    def cv(value: Decimal, day: Any) -> Decimal:
        return value if rates is None else rates.convert(value, str(day or ""))

    tiles = {key: Decimal(0) for key in TILE_KEYS}
    for row in gains:
        gain = _dec(row.get("Gain / loss")) if rates is None else gain_gbp(row, rates)
        tiles["capital_gains"] += gain
        if "external gain" in str(row.get("Notes") or "").casefold():
            tiles["other_gains"] += gain
    if income is not None:
        tiles["income"] = sum(
            (cv(_dec(row.get("Value (USD)")), row.get("Date")) for row in income), Decimal(0)
        )
    for row in history:
        tag = str(row.get("Tag") or "").strip().casefold()
        value = cv(_dec(row.get("Net Value (USD)")), row.get("Date"))
        if income is None and tag in INCOME_TAGS:
            tiles["income"] += value
        if tag in COST_TAGS:
            tiles["costs"] += value
        if tag in GIFT_TAGS:
            tiles["gifts"] += value
        if str(row.get("Type") or "").strip().casefold() == "transfer":
            tiles["costs"] += cv(_dec(row.get("Fee Value (USD)")), row.get("Date"))
    for item in adjustments:
        amount = adjustment_amount(item, rates)
        for key in item.get("tiles") or ():
            if key in tiles:
                tiles[key] += amount
    return tiles


BUYBACK_NOTE = "bnb rule pool"
BUYBACK_LABEL = "Improvement on Koinly decided by Mark, 5 Dec 2026"
BUYBACK_TEXT = (
    BUYBACK_LABEL + ": on 30-day (bed and breakfast) matches, the rows Koinly marks"
    ' "Bnb rule pool", cost is converted at the Bank of England rate for the buy-back date'
    " (Date Acquired). Same-day and section 104 rows, and all proceeds, use the sale date."
)


def buyback(row: Mapping[str, Any]) -> bool:
    """Whether Koinly matched this capital gains row under the 30-day rule."""
    return str(row.get("Notes") or "").strip().casefold().startswith(BUYBACK_NOTE)


def cost_gbp(row: Mapping[str, Any], rates: DailyRates) -> Decimal:
    """The row's cost in pounds.

    Sale-date rate, except on a 30-day match, where the buy-back date (Date Acquired) is used
    as Mark decided on 5 Dec 2026. A buy-back date with no rate within the seven days back is
    recorded and that row's cost stays at the sale-date rate.
    """
    cost = _dec(row.get("Cost (USD)"))
    sold = str(row.get("Date Sold") or "")
    if not buyback(row):
        return rates.convert(cost, sold)
    return rates.convert_buyback(cost, sold, str(row.get("Date Acquired") or ""))


def gain_gbp(row: Mapping[str, Any], rates: DailyRates) -> Decimal:
    """The row's gain in pounds: the Koinly gain at the sale-date rate, less any cost change.

    Only a 30-day match changes: its cost moves from the sale-date to the buy-back-date rate.
    """
    sold = str(row.get("Date Sold") or "")
    gain = rates.convert(_dec(row.get("Gain / loss")), sold)
    if not buyback(row):
        return gain
    at_sale = rates.rate_on(sold)
    if at_sale is None:
        return gain
    return gain - (cost_gbp(row, rates) - _dec(row.get("Cost (USD)")) * at_sale)


def adjustment_amount(item: Mapping[str, Any], rates: Optional[DailyRates] = None) -> Decimal:
    """One adjustment, in US dollars or (with ``rates``) pounds.

    An adjustment may list its own dated amounts in ``rows`` (each ``date`` and ``usd``, and
    ``approximate`` when the date is a period end rather than the row's own date), or carry one
    ``date``. With neither, it has no date and takes the indicative rate; that is recorded so
    the output can say so.
    """
    if rates is None:
        return _dec(item.get("usd"))
    dated = [row for row in item.get("rows") or () if isinstance(row, dict)]
    if dated:
        label = str(item.get("label") or "")
        return sum((rates.convert_row(label, row) for row in dated), Decimal(0))
    if item.get("date"):
        return rates.convert(_dec(item.get("usd")), str(item.get("date")))
    return rates.convert_undated(str(item.get("label") or ""), _dec(item.get("usd")))


def load_adjustments(folder: Path) -> Tuple[List[Dict[str, Any]], str]:
    path = folder / ADJUSTMENTS
    if not path.is_file():
        return [], ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return [], f"{ADJUSTMENTS} could not be read."
    items = [item for item in (data if isinstance(data, list) else []) if isinstance(item, dict)]
    return items, rows_problem(items)


def rows_problem(items: Sequence[Mapping[str, Any]]) -> str:
    """Says which adjustments have ``rows`` that do not add up to their ``usd``."""
    wrong = []
    for item in items:
        rows = [row for row in item.get("rows") or () if isinstance(row, dict)]
        if not rows:
            continue
        total = sum((_dec(row.get("usd")) for row in rows), Decimal(0))
        if abs(total - _dec(item.get("usd"))) > Decimal("0.01"):
            wrong.append(f"{item.get('label') or ''} (rows US${total:,.2f})")
    if not wrong:
        return ""
    return f"{ADJUSTMENTS}: rows do not add up to the amount for " + "; ".join(wrong) + "."


def basis_name(root: Path, year: int) -> str:
    """ "Koinly-matching" when this year's figures come from a Koinly pack, else "Desk engine"."""
    if not enabled(year):
        return "Desk engine"
    label = f"{year - 1}-{str(year)[-2:]}"
    files = find_files(Path(root) / MIRROR_DIR / label)
    found = files["history"] is not None and files["gains"] is not None
    return "Koinly-matching" if found else "Desk engine"


def load_pack(root: Path, label: str) -> Optional[Dict[str, Any]]:
    """The Koinly rows in ``koinly-mirror/<label>``, or None when the pack is missing.

    The result holds ``history``, ``gains``, ``income`` (None without an income report),
    ``adjustments`` and ``problem``.
    """
    folder = Path(root) / MIRROR_DIR / label
    files = find_files(folder)
    if files["history"] is None or files["gains"] is None:
        return None
    adjustments, problem = load_adjustments(folder)
    return {
        "history": read_report(files["history"]),
        "gains": read_report(files["gains"]),
        "income": read_report(files["income"]) if files["income"] else None,
        "adjustments": adjustments,
        "problem": problem,
    }


def reference_rate(root: Path, label: str) -> Optional[Decimal]:
    """Pounds per US dollar for the year, from ``bridge-reference.json``, or None."""
    path = Path(root) / "bridge-reference.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    block = data.get(label) if isinstance(data, dict) else None
    rate = _dec_or_none(block.get("gbp_per_usd")) if isinstance(block, dict) else None
    return rate if rate is not None and rate > 0 else None


def mirror_values(root: Path, year: int, label: str) -> Optional[Dict[str, Any]]:
    """The mirror tiles in US dollars and pounds, or None when it is off or the pack is missing.

    The result holds ``tiles`` (US dollars), ``gbp`` (pounds at the Bank of England daily rate
    per row, or None without a rates file), ``indicative`` (US dollars at the one yearly rate,
    a cross-check), ``rate`` (that yearly rate), ``rates_report`` (days with no rate and
    undated adjustments), ``rates_source``, ``adjustments``, ``problem`` and ``counts``.
    """
    if not enabled(year):
        return None
    pack = load_pack(root, label)
    if pack is None:
        return None
    args = (pack["history"], pack["gains"], pack["income"], pack["adjustments"])
    usd = mirror_tiles(*args)
    rate = reference_rate(root, label)
    table, source = load_rates(root)
    daily = DailyRates(table, rate) if table else None
    gbp = mirror_tiles(*args, rates=daily) if daily else None
    return {
        "tiles": usd,
        "gbp": gbp,
        "indicative": {key: value * rate for key, value in usd.items()} if rate else None,
        "rate": rate,
        "rates_report": daily.report() if daily else None,
        "rates_source": source,
        "adjustments": pack["adjustments"],
        "problem": pack["problem"],
        "counts": {"history": len(pack["history"]), "gains": len(pack["gains"])},
    }


def mirror_view(
    root: Path, year: int, label: str, koinly_usd: Mapping[str, Any], rate: Optional[Decimal]
) -> Dict[str, Any]:
    """The mirror beside the Koinly tiles as signed off.

    Pounds are at the Bank of England daily rate per row. The indicative pounds (one rate for
    the year) are a cross-check, and the gap to the signed-off figure is in indicative pounds.
    """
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
                "mirror_gbp": _money(values["gbp"][key], "\u00a3") if values["gbp"] else "",
                "indicative_gbp": _money(tiles[key] * rate, "\u00a3") if rate else "",
                "gap_gbp": _money(gap * rate, "\u00a3") if rate and gap is not None else "",
            }
        )
    return {
        "enabled": True,
        "ready": True,
        "why": values["problem"],
        "rows": rows,
        "counts": values["counts"],
        "rates": _rates_view(values),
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


def _rates_view(values: Mapping[str, Any]) -> Dict[str, Any]:
    report = values["rates_report"]
    if report is None:
        return {"source": "", "text": "No Bank of England rates file could be read.", "gaps": ""}
    gaps = []
    if report["missing_rows"]:
        gaps.append(
            f"{report['missing_rows']} row(s) have no rate and are left out"
            f" ({_money(report['missing_usd'], 'US$')}); days: " + ", ".join(report["missing_days"])
        )
    if report["undated"]:
        gaps.append(
            "No date, so the indicative rate is used: " + "; ".join(report["undated"]) + "."
        )
    if report.get("approximate"):
        gaps.append(approximate_text(report))
    return {"source": values["rates_source"], "text": SOURCE, "gaps": " ".join(gaps)}


def approximate_text(report: Mapping[str, Any]) -> str:
    """Names the adjustment rows converted at a period-end date, so approximate."""
    found = list(report.get("approximate") or ())
    return (
        f"{len(found)} adjustment row(s) carry a period-end date, not their own, so their pounds"
        " are approximate: " + "; ".join(found) + "."
    )


def _cells(line: str) -> List[str]:
    return [cell.strip() for cell in next(csv.reader([line]), [])]


def dec(value: Any) -> Decimal:
    """A Koinly number as a Decimal; blank or unreadable is zero."""
    return _dec(value)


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
