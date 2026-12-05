# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""The desk-to-Koinly bridge page for one tax year. It reads; it never edits either figure.

Desk figures are pounds, computed live from the desk's own bundle. The signed-off Koinly
figures and any pound effects are real data, so they never live in the repository. They come
from two optional JSON files in the desk data folder, ``bridge-reference.json`` and
``bridge-whatif.json``, keyed by tax year label such as ``2025-26``. Their fields are listed
in ``docs/bridge-files.md``. A missing file means "Koinly reference not loaded" or "pound
effect: not yet run". This page never computes a pound effect by changing tags on live data.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from dateutil import tz

from .bridge_config import VERSION, lines_for, sections
from .koinly_mirror import TILE_KEYS, mirror_values, mirror_view
from .matching import needs_tag, paired_ids
from .report_files import bundle_figures, load_bundle, tile_costs, tile_gifts

REFERENCE_FILE = "bridge-reference.json"
WHATIF_FILE = "bridge-whatif.json"
NOTES_FILE = "bridge-notes.json"
_LONDON = tz.gettz("Europe/London")
_REVIEW = "_Needs-Review"
_QUEUE_OUT = {"withdrawal", "crypto_withdrawal"}
TILES: Tuple[Tuple[str, str], ...] = (
    ("capital_gains", "Capital gains"),
    ("income", "Income"),
    ("costs", "Costs & expenses"),
    ("other_gains", "Other gains (futures, derivatives etc)"),
    ("gifts", "Gifts, donations & lost assets"),
)
NOT_RUN = "\u00a3 effect: not yet run"
CANNOT = "cannot be calculated yet"
_TOP = 10
_LP_TAGS = (("koinly tag: liquidity in", "in"), ("koinly tag: liquidity out", "out"))


def year_label(year: int) -> str:
    """2026 -> '2025-26'."""
    return f"{year - 1}-{str(year)[-2:]}"


def parse_year(text: str) -> Optional[int]:
    """'2025-26' or '2026' -> 2026. Anything else is None."""
    value = text.strip()
    if len(value) == 7 and value[4] == "-" and value[:4].isdigit() and value[5:].isdigit():
        start = int(value[:4])
        if str(start + 1)[-2:] == value[5:]:
            return start + 1
        return None
    return int(value) if value.isdigit() and len(value) == 4 else None


def load_year_file(root: Path, name: str, label: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """One year's block from an optional JSON file. Returns (block or None, problem text)."""
    path = Path(root) / name
    if not path.is_file():
        return None, ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, f"{name} could not be read."
    block = data.get(label) if isinstance(data, dict) else None
    if not isinstance(block, dict):
        return None, ""
    return block, ""


def bridge_model(desk: Any, period: Mapping[str, Any]) -> Dict[str, Any]:
    """Everything the bridge page shows for one tax year."""
    year = int(period["year"])
    label = year_label(year)
    bundle = load_bundle(desk, period["start"], period["end"], year)
    reference, ref_problem = load_year_file(desk.root, REFERENCE_FILE, label)
    whatif, whatif_problem = load_year_file(desk.root, WHATIF_FILE, label)
    notes, notes_problem = load_notes(desk.root, label)
    desk_tiles = desk_tile_values(bundle)
    parts = cost_parts(bundle)
    rows = list(bundle.get("rows") or [])
    used = paired_ids(desk)
    review = review_split(list(bundle.get("all_rows") or rows), rows, used, year)
    lines = [
        _apply_note(_line(item, rows, whatif, review), notes)
        for item in lines_for(year)
        if item["section"] != "F"
    ]
    return {
        "year": year,
        "label": label,
        "version": VERSION,
        "sections": _grouped(lines),
        "tiles": tile_rows(desk_tiles, reference),
        "cost_parts": [
            {"title": title, "desk": _gbp(value), "note": note} for title, value, note in parts
        ],
        "reference": _reference_view(reference),
        "mirror": _mirror(desk.root, year, label, reference),
        "remainder": remainder(desk_tiles, reference, lines, parts),
        "problems": [text for text in (ref_problem, whatif_problem, notes_problem) if text],
        "review": {
            "difference": review["difference"],
            "zero_count": str(review["zero_count"]),
            "run_equivalent": str(len(review["primary"]) + review["zero_count"]),
        },
        "whatif_loaded": whatif is not None,
    }


def koinly_matching_tiles(root: Path, year: int) -> Optional[Dict[str, Any]]:
    """The Koinly-matching tax-year tiles for a mirror year, or None to keep the desk figures.

    US dollars are the Koinly figures. Pounds are converted per row at the Bank of England
    daily rate and then summed. ``indicative`` is the one yearly rate, kept as a cross-check.
    With no rates file the pound values are None and the page shows dollars only.
    """
    label = year_label(year)
    values = mirror_values(root, year, label)
    if values is None:
        return None
    usd = {key: values["tiles"][key] for key in TILE_KEYS}
    return {
        "label": label,
        "usd": usd,
        "gbp": values["gbp"],
        "indicative": values["indicative"],
        "rate": values["rate"],
        "rates_report": values["rates_report"],
        "rates_source": values["rates_source"],
        "adjustments": len(values["adjustments"]),
    }


def _mirror(
    root: Path, year: int, label: str, reference: Optional[Mapping[str, Any]]
) -> Dict[str, Any]:
    koinly = (reference or {}).get("koinly_usd") or {}
    view = mirror_view(
        root, year, label, koinly if isinstance(koinly, Mapping) else {}, _rate(reference)
    )
    titles = dict(TILES)
    for row in view.get("rows") or []:
        row["title"] = titles.get(row["key"], row["key"])
    return view


def desk_tile_values(bundle: Mapping[str, Any]) -> Dict[str, Decimal]:
    """The five tiles as the tax year page shows them, in pounds."""
    figures = bundle_figures(bundle)
    values = {key: _dec(figures.get(key)) for key, _title in TILES}
    values["costs"] = _dec(tile_costs(bundle).get("fees"))
    values["gifts"] = _dec(tile_gifts(bundle).get("total"))
    return {key: value if value is not None else Decimal(0) for key, value in values.items()}


def tile_rows(
    desk_tiles: Mapping[str, Decimal], reference: Optional[Mapping[str, Any]]
) -> List[Dict[str, str]]:
    """Desk pounds beside Koinly dollars as signed off and the indicative pound conversion."""
    rate = _rate(reference)
    koinly = (reference or {}).get("koinly_usd") or {}
    rows = []
    for key, title in TILES:
        usd = _dec(koinly.get(key)) if isinstance(koinly, Mapping) else None
        gbp = usd * rate if usd is not None and rate is not None else None
        rows.append(
            {
                "key": key,
                "title": title,
                "desk": _gbp(desk_tiles.get(key)),
                "koinly_usd": _usd(usd),
                "koinly_gbp": _gbp(gbp),
                "difference": _gbp(gbp - desk_tiles[key]) if gbp is not None else CANNOT,
            }
        )
    return rows


_COST_PARTS: Tuple[Tuple[str, str, str], ...] = (
    ("disposal_fees", "Fees on disposals", ""),
    (
        "transfer_fees",
        "Network fees on transfers",
        "already counted in gains as a small disposal; shown for comparison only",
    ),
    ("income_futures", "Income and futures expenses", ""),
)


def cost_parts(bundle: Mapping[str, Any]) -> List[Tuple[str, Decimal, str]]:
    """The three fee sub-lines of the desk Costs tile, as on the tax year page."""
    tile = tile_costs(bundle)
    return [(title, _dec(tile.get(key)) or Decimal(0), note) for key, title, note in _COST_PARTS]


def remainder(
    desk_tiles: Mapping[str, Decimal],
    reference: Optional[Mapping[str, Any]],
    lines: Sequence[Mapping[str, Any]],
    parts: Sequence[Tuple[str, Decimal, str]] = (),
) -> Dict[str, Any]:
    """Koinly (indicative pounds) minus the live desk per tile, with nothing taken off.

    The effects of rulings (ruled desk minus live desk, each measured on its own against the
    live desk) are listed separately, with Koinly minus the ruled desk beside them.
    """
    rate = _rate(reference)
    koinly = (reference or {}).get("koinly_usd") or {}
    if rate is None or not isinstance(koinly, Mapping):
        return {"ready": False, "text": CANNOT, "why": "Koinly reference not loaded", "rows": []}
    gaps: Dict[str, Optional[Decimal]] = {}
    rows = []
    for key, title in TILES:
        usd = _dec(koinly.get(key))
        gaps[key] = usd * rate - desk_tiles[key] if usd is not None else None
        rows.append({"key": key, "title": title, "value": _gbp(gaps[key]) or CANNOT})
    costs_gap = gaps.get("costs")
    split = [
        {
            "title": title,
            "desk": _gbp(value),
            "without": _gbp(costs_gap + value) if costs_gap is not None else CANNOT,
            "note": note,
        }
        for title, value, note in parts
    ]
    pending = sum(1 for line in lines if line.get("effect_kind") == "pending")
    return {
        "ready": True,
        "text": "",
        "why": "",
        "rows": rows,
        "costs_split": split,
        "effects": effects_block(lines, gaps),
        "pending": pending,
    }


def effects_block(
    lines: Sequence[Mapping[str, Any]], gaps: Mapping[str, Optional[Decimal]]
) -> Dict[str, Any]:
    loaded = [line for line in lines if line.get("effect_map")]
    if not loaded:
        return {"lines": [], "sum": [], "ruled": [], "unassigned": ""}
    sums = {key: Decimal(0) for key, _title in TILES}
    unassigned = Decimal(0)
    rows = []
    for line in loaded:
        effects = line["effect_map"]
        for key, value in effects.items():
            if key in sums:
                sums[key] += value
            else:
                unassigned += value
        rows.append(
            {
                "title": line["title"],
                "cells": [_gbp(effects.get(key)) for key, _title in TILES],
            }
        )
    ruled = []
    for key, title in TILES:
        gap = gaps.get(key)
        ruled.append(
            {
                "title": title,
                "remainder": _gbp(gap) or CANNOT,
                "sum": _gbp(sums[key]),
                "value": _gbp(gap - sums[key]) if gap is not None else CANNOT,
            }
        )
    return {
        "lines": rows,
        "sum": [_gbp(sums[key]) for key, _title in TILES],
        "ruled": ruled,
        "unassigned": _gbp(unassigned) if unassigned else "",
    }


def load_notes(root: Path, label: str) -> Tuple[Dict[str, Any], str]:
    """Optional local wording per line id, from ``bridge-notes.json``.

    Entries under the tax year label win; line ids at the top level apply to every year.
    """
    path = Path(root) / NOTES_FILE
    if not path.is_file():
        return {}, ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}, f"{NOTES_FILE} could not be read."
    if not isinstance(data, dict):
        return {}, ""
    notes = {
        key: value
        for key, value in data.items()
        if isinstance(value, dict) and parse_year(key) is None
    }
    block = data.get(label)
    if isinstance(block, dict):
        notes.update({key: value for key, value in block.items() if isinstance(value, dict)})
    return notes, ""


def review_split(
    all_rows: Sequence[Mapping[str, Any]],
    period_rows: Sequence[Mapping[str, Any]],
    used: Any,
    year: int,
) -> Dict[str, Any]:
    """Section C: the primary set, the needs-your-tag queue and why their counts differ.

    The primary set copies the what-if run 5 rule: type ``_Needs-Review`` with a sell asset,
    in the tax year by Europe/London date, valued at the sell value. Rows valued at nil are
    kept out of the primary set and counted separately.
    """
    primary: List[Dict[str, str]] = []
    zero = 0
    keys = set()
    for row in all_rows:
        if str(row.get("type") or "") != _REVIEW or not str(row.get("sell_asset") or "").strip():
            continue
        if _london_year(row) != year:
            continue
        if (_dec(row.get("sell_value")) or Decimal(0)) == 0:
            zero += 1
            continue
        primary.append(_drill(row, _cause(row)))
        keys.add(_key(row))
    primary.sort(key=lambda item: _dec(item["value"]) or Decimal(0), reverse=True)
    queue_rows = [row for row in period_rows if needs_tag([row], used)]
    queue = sorted(
        (_drill(row, _cause(row)) for row in queue_rows),
        key=lambda item: _dec(item["value"]) or Decimal(0),
        reverse=True,
    )
    queue_keys = {_key(row) for row in queue_rows}
    withdrawals = sum(
        1
        for row in queue_rows
        if _key(row) not in keys and str(row.get("type") or "").casefold() in _QUEUE_OUT
    )
    return {
        "primary": primary,
        "queue": queue,
        "zero_count": zero,
        "difference": _difference(
            len(primary),
            len(queue),
            len(keys - queue_keys),
            withdrawals,
            len(queue_keys - keys) - withdrawals,
        ),
    }


def _difference(primary: int, queue: int, only_primary: int, withdrawals: int, other: int) -> str:
    if primary == queue and not only_primary and not withdrawals and not other:
        return ""
    parts = []
    if only_primary:
        parts.append(
            f"{only_primary} primary row(s) are not in the queue (already paired as an own-wallet"
            " move, carrying a tag, or also receiving something)"
        )
    if withdrawals:
        parts.append(
            f"{withdrawals} queue row(s) are untagged Withdrawal rows, which the primary set"
            " does not include"
        )
    if other:
        parts.append(
            f"{other} queue row(s) have no value or fall on the other side of the tax year"
            " by UK date"
        )
    gap = primary - queue
    sign = "+" if gap > 0 else ""
    return f"Primary minus queue: {sign}{gap} rows. " + "; ".join(parts) + "."


def _apply_note(line: Dict[str, Any], notes: Mapping[str, Any]) -> Dict[str, Any]:
    note = notes.get(line["id"])
    if not isinstance(note, Mapping):
        return line
    if str(note.get("text") or "").strip():
        line["detail"] = str(note["text"]).strip()
    if str(note.get("hmrc_ref") or "").strip():
        line["refs"] = [str(note["hmrc_ref"]).strip()]
    if str(note.get("status") or "").strip():
        line["status"] = str(note["status"]).strip()
    if str(note.get("who") or "").strip():
        line["who"] = str(note["who"]).strip()
    line["verdict"] = ""
    return line


def _london_year(row: Mapping[str, Any]) -> Optional[int]:
    text = str(row.get("timestamp") or "").strip()
    try:
        if text.endswith(" UTC"):
            moment = datetime.strptime(text, "%Y-%m-%dT%H:%M:%S UTC").replace(tzinfo=timezone.utc)
        else:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=timezone.utc)
        day = moment.astimezone(_LONDON).date()
    except ValueError:
        try:
            day = date.fromisoformat(str(row.get("date") or "")[:10])
        except ValueError:
            return None
    return day.year + 1 if (day.month, day.day) >= (4, 6) else day.year


def _key(row: Mapping[str, Any]) -> Tuple[str, ...]:
    ident = str(row.get("id") or "")
    if ident:
        return (ident,)
    fields = ("timestamp", "type", "sell_asset", "sell_quantity", "wallet")
    return tuple(str(row.get(name) or "") for name in fields)


def _total(found: Sequence[Mapping[str, str]]) -> Decimal:
    return sum((_dec(row["value"]) or Decimal(0) for row in found), Decimal(0))


def lp_rows(rows: Sequence[Mapping[str, Any]]) -> List[Dict[str, str]]:
    """Rows whose Koinly import note says Liquidity in or Liquidity out."""
    found = []
    for row in rows:
        note = str(row.get("note") or "").casefold()
        for tag, direction in _LP_TAGS:
            if tag in note:
                found.append(_drill(row, f"Liquidity {direction}"))
                break
    return found


def lp_groups(found: Sequence[Mapping[str, str]]) -> List[Dict[str, str]]:
    """Row counts and pound value per direction and leg type."""
    groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for item in found:
        key = (item["cause"], item["type"])
        group = groups.setdefault(key, {"count": 0, "value": Decimal(0)})
        group["count"] += 1
        group["value"] += _dec(item["value"]) or Decimal(0)
    return [
        {
            "direction": direction,
            "type": kind,
            "count": str(group["count"]),
            "value": _gbp(group["value"]),
        }
        for (direction, kind), group in sorted(groups.items())
    ]


def zero_gift_received(rows: Sequence[Mapping[str, Any]]) -> int:
    """Untagged Gift-Received rows that carry no value. Count only."""
    count = 0
    for row in rows:
        if str(row.get("type") or "").casefold() != "gift-received":
            continue
        if str(row.get("tag") or "").strip():
            continue
        if (_dec(row.get("buy_value")) or Decimal(0)) == 0:
            count += 1
    return count


def _line(
    item: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    whatif: Optional[Mapping[str, Any]],
    review: Mapping[str, Any],
) -> Dict[str, Any]:
    line = dict(item)
    line.update({"rows": [], "groups": [], "parts": [], "count": "", "value": "", "verdict": ""})
    kind = item.get("kind")
    if kind == "review_primary":
        found = review["primary"]
        line.update(rows=found[:_TOP], count=str(len(found)), value=_gbp(_total(found)))
    elif kind == "untagged":
        found = review["queue"]
        line.update(count=str(len(found)), value=_gbp(_total(found)))
    elif kind == "lp":
        found = lp_rows(rows)
        line.update(rows=found, groups=lp_groups(found), count=str(len(found)))
    elif kind == "zero_gift_received":
        line["count"] = str(zero_gift_received(rows))
    _effect(line, kind, whatif)
    return line


def _effect(line: Dict[str, Any], kind: Any, whatif: Optional[Mapping[str, Any]]) -> None:
    line["effect_map"] = {}
    if kind in {"untagged", "review_primary", "zero_gift_received"} or line["section"] == "A":
        line["effect"] = "\u2014"
        line["effect_kind"] = "none"
        return
    loaded = (whatif or {}).get(line["id"])
    effects = effects_of(loaded) if isinstance(loaded, Mapping) else {}
    if not isinstance(loaded, Mapping) or not effects:
        line["effect"] = NOT_RUN
        line["effect_kind"] = "pending"
        return
    titles = dict(TILES)
    line["effect_map"] = effects
    if list(effects) == [""]:
        line["effect"] = _gbp(effects[""])
    else:
        line["effect"] = "; ".join(
            f"{titles.get(key, 'No tile')}: {_gbp(value)}" for key, value in effects.items()
        )
    line["effect_kind"] = "loaded"
    line["parts"] = effect_parts(loaded)
    line["source"] = str(loaded.get("source") or "")
    if loaded.get("row_count") is not None and not line["count"]:
        line["count"] = str(loaded.get("row_count"))
    if str(loaded.get("status") or "") == "confirmed":
        line["status"] = "confirmed"
    if loaded.get("who"):
        line["who"] = str(loaded.get("who"))


def effect_parts(loaded: Mapping[str, Any]) -> List[Dict[str, str]]:
    """Optional ``parts`` [{label, effect_gbp}] shown under a line; display only, not summed."""
    raw = loaded.get("parts")
    if not isinstance(raw, list):
        return []
    parts = []
    for item in raw:
        if not isinstance(item, Mapping) or _dec(item.get("effect_gbp")) is None:
            continue
        parts.append(
            {"label": str(item.get("label") or ""), "value": _gbp(_dec(item.get("effect_gbp")))}
        )
    return parts


def effects_of(loaded: Mapping[str, Any]) -> Dict[str, Decimal]:
    """``effects`` {tile: pounds}, or the older single ``effect_gbp`` with an optional tile."""
    keys = dict(TILES)
    raw = loaded.get("effects")
    if isinstance(raw, Mapping):
        found = {str(key): _dec(value) for key, value in raw.items() if str(key) in keys}
        return {
            key: value
            for key, _title in TILES
            for name, value in found.items()
            if name == key and value is not None
        }
    value = _dec(loaded.get("effect_gbp"))
    if value is None:
        return {}
    tile = str(loaded.get("tile") or "")
    return {tile if tile in keys else "": value}


def _grouped(lines: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for letter, title in sections():
        out.append(
            {
                "letter": letter,
                "title": title,
                "lines": [line for line in lines if line["section"] == letter],
            }
        )
    return out


def _reference_view(reference: Optional[Mapping[str, Any]]) -> Dict[str, str]:
    if reference is None:
        return {"loaded": "", "rate": "", "rate_label": "", "net_usd": "", "signed_off": ""}
    rate = _rate(reference)
    return {
        "loaded": "yes",
        "rate": f"{rate}" if rate is not None else "",
        "rate_label": str(reference.get("rate_label") or ""),
        "net_usd": _usd(_dec(reference.get("net_usd"))),
        "signed_off": str(reference.get("signed_off") or ""),
    }


def _drill(row: Mapping[str, Any], cause: str) -> Dict[str, str]:
    buying = bool(row.get("buy_asset") or row.get("buy_value"))
    side = "buy" if buying else "sell"
    value = _dec(row.get(f"{side}_value")) or Decimal(0)
    return {
        "date": str(row.get("date") or row.get("timestamp") or "")[:10],
        "asset": str(row.get(f"{side}_asset") or row.get("asset") or ""),
        "quantity": str(row.get(f"{side}_quantity") or ""),
        "type": str(row.get("type") or ""),
        "value": f"{value.quantize(Decimal('0.01'))}",
        "cause": cause,
    }


def _cause(row: Mapping[str, Any]) -> str:
    note = str(row.get("note") or "")
    index = note.casefold().find("koinly tag:")
    if index >= 0:
        return note[index:].split(";")[0].strip()
    kind = str(row.get("type") or "")
    if kind == "_Needs-Review":
        return "Imported as needs review"
    if kind:
        return f"Imported as {kind}, not paired with a deposit"
    return ""


def _rate(reference: Optional[Mapping[str, Any]]) -> Optional[Decimal]:
    if not reference:
        return None
    rate = _dec(reference.get("gbp_per_usd"))
    return rate if rate is not None and rate > 0 else None


def _dec(value: Any) -> Optional[Decimal]:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value).replace(",", "").replace("\u00a3", "").replace("$", ""))
    except InvalidOperation:
        return None


def _gbp(value: Optional[Decimal]) -> str:
    if value is None:
        return ""
    text = f"\u00a3{abs(value):,.2f}"
    return f"-{text}" if value < 0 else text


def _usd(value: Optional[Decimal]) -> str:
    if value is None:
        return ""
    text = f"US${abs(value):,.2f}"
    return f"-{text}" if value < 0 else text
