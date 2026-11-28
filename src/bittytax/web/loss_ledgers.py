# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Three loss ledgers. None of these figures is confirmed for filing."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .allocation_desk import mark_negligible, negligible_claims
from .errors import DeskError
from .losses import allocate, claim_deadline, deadline_warning, load_claims, load_opening
from .report_io import ACCOUNTANT, BANNER, money, pence, read_json, write_json
from .rules import parameter
from .taxyear import tax_year_containing

LEDGER_LABEL = f"{ACCOUNTANT}. {BANNER}"
BUCKETS: Tuple[Tuple[str, str], ...] = (
    ("futures", "Futures"),
    ("derivatives", "Derivatives"),
    ("staking", "Staking"),
    ("other", "Other miscellaneous income"),
)
_BUCKET_IDS = {key for key, _title in BUCKETS}
_NOTE = (
    "Brought-forward losses reduce gains down to the annual exempt amount. "
    "They do not reduce gains below that amount. "
    "A loss must be claimed within four years of 5 April. "
    "A loss on a disposal to a connected person stays with that person "
    "and is not in the general carry forward."
)
_MISC_NOTE = (
    "Futures and miscellaneous losses never offset capital gains. "
    "A loss only reduces later income of the same bucket. "
    "The four buckets are an ACCOUNTANT item and are unconfirmed. "
    "The trading and miscellaneous allowance test uses gross receipts. "
    "The allowance is not elected."
)


def claim_whole_pool(
    root: Path,
    asset: str,
    who: str,
    value: str,
    on_date: str,
    pool_cost: str,
    pool_quantity: str,
    claim_quantity: str = "",
    book_quantity: str = "",
) -> Dict[str, str]:
    """Record a negligible-value claim for the whole section 104 pool.

    A quantity that is not the whole pool is refused. The row is an accountant item.
    """
    pool = _quantity(pool_quantity)
    claimed = pool if not str(claim_quantity).strip() else _quantity(claim_quantity)
    book = _quantity(book_quantity) if str(book_quantity).strip() else pool
    if claimed != pool or book != pool:
        raise DeskError("A negligible-value claim covers the whole section 104 pool.")
    entry = mark_negligible(
        root,
        asset,
        who,
        value=value,
        on_date=on_date,
        pool_cost=pool_cost,
    )
    _stamp(root, f"{pool}")
    entry["accountant"] = ACCOUNTANT
    entry["pool_quantity"] = f"{pool}"
    entry["whole_pool"] = "true"
    entry["confirmed"] = "false"
    entry["label"] = LEDGER_LABEL
    return entry


def negligible_schedule(claims: Sequence[Mapping[str, Any]], year: int = 0) -> Dict[str, Any]:
    """Every claim, with the claim date and an accountant flag."""
    rows = []
    for claim in claims:
        when = str(claim.get("claim_date") or claim.get("date") or "")
        if year and when and not _in_year(when, year):
            continue
        whole = str(claim.get("whole_pool") or "") == "true"
        rows.append(
            {
                "asset": str(claim.get("asset") or claim.get("payment") or ""),
                "claim_date": when,
                "pool_cost": str(claim.get("pool_cost") or ""),
                "pool_quantity": str(claim.get("pool_quantity") or ""),
                "loss": str(claim.get("loss") or ""),
                "whole_pool": "yes" if whole else "no",
                "accountant": ACCOUNTANT,
                "confirmed": "no",
                "label": LEDGER_LABEL,
            }
        )
    return {
        "rows": rows,
        "banner": BANNER,
        "accountant": ACCOUNTANT,
        "confirmed": False,
        "note": "A negligible-value claim covers the whole section 104 pool of a token.",
    }


def capital_ledger(
    years: Sequence[Mapping[str, Any]],
    brought: Decimal,
    allowances: Mapping[int, Decimal],
    today: date,
    claims: Optional[Mapping[str, str]] = None,
    opening_year: int = 0,
) -> Dict[str, Any]:
    """Losses by year. Connected-person losses are kept out of the general pool."""
    status = claims or {}
    opening = Decimal(0) if opening_year else _positive(brought)
    person_brought: Dict[str, Decimal] = {}
    rows = []
    for item in years:
        ending = int(item["year"])
        if opening_year and ending == opening_year:
            opening = _positive(brought)
        allowance = allowances.get(ending, Decimal(0))
        gains = money(item.get("gains"))
        losses = money(item.get("losses"))
        connected = _connected(item.get("connected") or [])
        result = allocate(gains, losses, opening, allowance)
        deadline = claim_deadline(ending)
        claim = status.get(str(ending), "unclaimed")
        gross = result["gross_losses"]
        warning = deadline_warning(deadline, today) if gross > 0 or connected else ""
        people = _relieve_connected(connected, person_brought)
        for person in people:
            person_brought[person["person"]] = money(person["carried"])
        rows.append(
            {
                "year": str(ending),
                "gains": pence(result["gains"]),
                "gross_losses": pence(gross),
                "used_current": pence(result["used_current"]),
                "brought": pence(result["brought"]),
                "brought_used": pence(result["brought_used"]),
                "carried": pence(result["carried"]),
                "allowance": pence(result["allowance"]),
                "claim_status": claim,
                "deadline": deadline,
                "warning": warning,
                "connected": people,
                "banner": BANNER,
                "confirmed": False,
            }
        )
        opening = result["carried"]
    return {"rows": rows, "banner": BANNER, "confirmed": False, "note": _NOTE}


def capital_ledger_for(desk: Any, today: Optional[date] = None) -> Dict[str, Any]:
    """The capital loss ledger for one desk, using the year configuration for the allowance."""
    when = today or date.today()
    saved = load_opening(desk.root)
    claims = load_claims(desk.root)
    connected = connected_by_year(list(desk.all_rows()))
    years = _ledger_years(desk, saved.get("year", ""), connected)
    packed = []
    allowances: Dict[int, Decimal] = {}
    for year in years:
        figures = _general_figures(desk, year, connected.get(year, []))
        raw = parameter(year, "annual_exempt_amount").strip()
        allowances[year] = money(raw) if raw else Decimal(0)
        packed.append(
            {
                "year": year,
                "gains": figures["gains"],
                "losses": figures["losses"],
                "connected": connected.get(year, []),
                "allowance_label": pence(allowances[year]) if raw else "not in the rule file",
            }
        )
    opening_year = int(saved["year"]) if str(saved.get("year") or "").isdigit() else 0
    board = capital_ledger(
        packed, money(saved.get("amount")), allowances, when, claims, opening_year
    )
    for row, source in zip(board["rows"], packed):
        row["allowance_label"] = source["allowance_label"]
    return board


def connected_person(row: Mapping[str, Any]) -> str:
    """The person named on a connected-person disposal, or blank."""
    text = " ".join(
        str(row.get(key) or "")
        for key in ("connected_person", "note", "tag", "wallet", "disposal_type")
    )
    folded = text.casefold()
    if "connected person" not in folded and "connected-person" not in folded:
        return ""
    named = str(row.get("connected_person") or "").strip()
    if named:
        return named[:80]
    marker = "connected person"
    start = folded.find(marker)
    tail = text[start + len(marker) :].lstrip(" :.-")
    person = tail.split(",")[0].strip()
    return (person or "connected person")[:80]


def connected_by_year(rows: Sequence[Mapping[str, Any]]) -> Dict[int, List[Dict[str, Any]]]:
    """Gains and losses grouped by tax year and connected person."""
    found: Dict[Tuple[int, str], Dict[str, Decimal]] = {}
    for row in rows:
        person = connected_person(row)
        if not person:
            continue
        when = _row_date(row)
        if when is None:
            continue
        gain = _row_gain(row)
        key = (tax_year_containing(when), person)
        bucket = found.setdefault(key, {"gain": Decimal(0), "loss": Decimal(0)})
        if gain >= 0:
            bucket["gain"] += gain
        else:
            bucket["loss"] += -gain
    grouped: Dict[int, List[Dict[str, Any]]] = {}
    for (year, person), amounts in sorted(found.items()):
        grouped.setdefault(year, []).append(
            {"person": person, "gain": amounts["gain"], "loss": amounts["loss"]}
        )
    return grouped


def miscellaneous_ledger(
    events: Sequence[Mapping[str, Any]],
    allowance: Decimal,
    trading_receipts: Optional[Mapping[int, Decimal]] = None,
) -> Dict[str, Any]:
    """Four ring-fenced miscellaneous buckets. Losses never touch capital gains."""
    trading = trading_receipts or {}
    by_year: Dict[int, Dict[str, Dict[str, Decimal]]] = {}
    for event in events:
        year = int(event["year"])
        bucket = str(event.get("bucket") or "")
        if bucket not in _BUCKET_IDS:
            raise DeskError("Use a futures, derivatives, staking or other miscellaneous bucket.")
        slot = by_year.setdefault(year, {})
        current = slot.setdefault(
            bucket, {"receipts": Decimal(0), "expenses": Decimal(0), "loss": Decimal(0)}
        )
        current["receipts"] += money(event.get("receipts"))
        current["expenses"] += money(event.get("expenses"))
        explicit = event.get("loss")
        if explicit not in (None, ""):
            current["loss"] += money(explicit)
    carried = {key: Decimal(0) for key in _BUCKET_IDS}
    rows = []
    for year in sorted(by_year):
        gross = Decimal(0)
        year_rows = []
        for key, title in BUCKETS:
            amounts = by_year[year].get(
                key, {"receipts": Decimal(0), "expenses": Decimal(0), "loss": Decimal(0)}
            )
            receipts = amounts["receipts"]
            expenses = amounts["expenses"]
            gross += receipts
            arising = amounts["loss"]
            if receipts < expenses:
                arising += expenses - receipts
            profit = receipts - expenses if receipts > expenses else Decimal(0)
            brought = carried[key]
            used = min(brought, profit)
            carried[key] = brought - used + arising
            year_rows.append(
                {
                    "year": str(year),
                    "bucket": key,
                    "title": title,
                    "receipts": pence(receipts),
                    "expenses": pence(expenses),
                    "loss": pence(arising),
                    "brought": pence(brought),
                    "used": pence(used),
                    "carried": pence(carried[key]),
                    "offsets_capital_gains": "no",
                    "capital_offset": "0.00",
                    "accountant": ACCOUNTANT,
                    "confirmed": "no",
                    "label": LEDGER_LABEL,
                }
            )
        other = trading.get(year, Decimal(0))
        rows.append(
            {
                "year": str(year),
                "buckets": year_rows,
                "allowance": _allowance_test(gross + other, allowance),
            }
        )
    return {
        "rows": rows,
        "buckets": [{"id": key, "title": title} for key, title in BUCKETS],
        "banner": BANNER,
        "accountant": ACCOUNTANT,
        "confirmed": False,
        "offsets_capital_gains": False,
        "note": _MISC_NOTE,
    }


def allowance_for(year: int) -> Dict[str, str]:
    """The trading and miscellaneous allowance from the year file, or 1000."""
    raw = parameter(year, "trading_misc_allowance").strip()
    if raw:
        return {"amount": pence(money(raw)), "source": "year configuration"}
    return {"amount": "1000.00", "source": "1000 when the year file has no figure"}


def miscellaneous_for(desk: Any, year: int) -> Dict[str, Any]:
    """Miscellaneous buckets for one tax year of desk rows."""
    events = []
    for row in desk.all_rows():
        when = _row_date(row)
        if when is None or tax_year_containing(when) != year:
            continue
        bucket = bucket_for(row)
        if not bucket:
            continue
        receipts, expenses, loss = _misc_amounts(row)
        events.append(
            {
                "year": year,
                "bucket": bucket,
                "receipts": receipts,
                "expenses": expenses,
                "loss": loss,
            }
        )
    figure = allowance_for(year)
    trading = money(parameter(year, "self_employment_receipts"))
    if not events:
        events = [
            {"year": year, "bucket": "futures", "receipts": "0", "expenses": "0", "loss": "0"}
        ]
    board = miscellaneous_ledger(events, money(figure["amount"]), {year: trading})
    board["allowance_source"] = figure["source"]
    return board


def bucket_for(row: Mapping[str, Any]) -> str:
    """Which miscellaneous bucket a row belongs to. Blank when it is capital."""
    kind = str(row.get("type") or row.get("income_type") or "").casefold()
    text = " ".join(
        str(row.get(key) or "") for key in ("type", "income_type", "tag", "note", "bucket")
    ).casefold()
    if "derivative" in text or "option" in text:
        return "derivatives"
    if kind.startswith("margin") or "future" in text or "perpetual" in text:
        return "futures"
    if "staking" in text:
        return "staking"
    if any(word in text for word in ("airdrop", "referral", "quest", "misc", "income")):
        return "other"
    return ""


def _allowance_test(gross: Decimal, allowance: Decimal) -> Dict[str, Any]:
    """Gross receipts against the allowance. The allowance is not elected."""
    band = allowance if allowance > 0 else Decimal(0)
    return {
        "gross_receipts": pence(gross),
        "allowance": pence(band),
        "within_allowance": 0 < gross <= band,
        "uses_gross_receipts": True,
        "elected": False,
        "accountant": ACCOUNTANT,
        "confirmed": False,
        "label": LEDGER_LABEL,
        "note": (
            "The test uses gross receipts, before expenses. "
            "The allowance is not elected. An accountant decides."
        ),
    }


def _relieve_connected(
    rows: Sequence[Mapping[str, Decimal]], brought: Mapping[str, Decimal]
) -> List[Dict[str, str]]:
    found = []
    for row in rows:
        person = str(row.get("person") or "connected person")
        gain = money(row.get("gain"))
        loss = money(row.get("loss"))
        opening = brought.get(person, Decimal(0))
        used_now = min(loss, gain)
        left = gain - used_now
        used_brought = min(opening, left)
        carried = opening - used_brought + (loss - used_now)
        found.append(
            {
                "person": person,
                "gain": pence(gain),
                "loss": pence(loss),
                "used": pence(used_now + used_brought),
                "carried": pence(carried),
                "in_general_pool": "no",
                "offsets_other_people": "no",
            }
        )
    return found


def _connected(value: object) -> List[Mapping[str, Any]]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, Mapping)]


def _stamp(root: Path, quantity: str) -> None:
    path = root / "negligible-claims.json"
    rows = read_json(path, [])
    if not isinstance(rows, list) or not rows:
        return
    last = rows[-1]
    if not isinstance(last, dict):
        return
    last["accountant"] = ACCOUNTANT
    last["pool_quantity"] = quantity
    last["whole_pool"] = "true"
    last["confirmed"] = "false"
    last["label"] = BANNER
    write_json(path, rows)


def _general_figures(
    desk: Any, year: int, connected: Sequence[Mapping[str, Any]]
) -> Dict[str, Decimal]:
    gains = Decimal(0)
    losses = Decimal(0)
    if desk.all_rows():
        try:
            report = desk.report(year)
        except DeskError:
            report = None
        summary = (report or {}).get("summary") or {}
        gains = money(summary.get("total_gain"))
        losses = money(summary.get("losses"))
    ring = sum((money(item.get("loss")) for item in connected), Decimal(0))
    if losses < ring:
        losses = Decimal(0)
    else:
        losses -= ring
    return {"gains": gains, "losses": losses}


def _ledger_years(
    desk: Any, opening_year: str, connected: Mapping[int, Sequence[Mapping[str, Any]]]
) -> List[int]:
    found = set(connected)
    if str(opening_year).isdigit():
        found.add(int(opening_year))
    for row in desk.all_rows():
        when = _row_date(row)
        if when is not None:
            found.add(tax_year_containing(when))
    return sorted(found)


def _positive(value: Decimal) -> Decimal:
    return value if value > 0 else Decimal(0)


def _misc_amounts(row: Mapping[str, Any]) -> Tuple[Decimal, Decimal, Decimal]:
    kind = str(row.get("type") or "")
    if kind == "Margin-Loss":
        return Decimal(0), Decimal(0), abs(money(row.get("sell_value") or row.get("gain")))
    if kind in {"Margin-Fee", "Margin-Fee-Rebate"}:
        return Decimal(0), abs(money(row.get("fee_value") or row.get("sell_value"))), Decimal(0)
    if kind == "Margin-Gain":
        return money(row.get("buy_value") or row.get("gain")), Decimal(0), Decimal(0)
    receipts = money(row.get("amount") or row.get("buy_value") or row.get("receipts"))
    expenses = money(row.get("fees") or row.get("fee_value") or row.get("expenses"))
    loss = money(row.get("loss"))
    return receipts, expenses, loss


def _row_gain(row: Mapping[str, Any]) -> Decimal:
    if row.get("gain") not in (None, ""):
        return money(row.get("gain"))
    proceeds = money(row.get("proceeds") or row.get("sell_value"))
    cost = money(row.get("cost") or row.get("buy_value"))
    if proceeds or cost:
        return proceeds - cost
    return Decimal(0)


def _row_date(row: Mapping[str, Any]) -> Optional[date]:
    text = str(row.get("date") or row.get("timestamp") or row.get("date_iso") or "")[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _in_year(value: str, year: int) -> bool:
    when = _row_date({"date": value})
    return when is not None and tax_year_containing(when) == year


def _quantity(value: str) -> Decimal:
    amount = money(value)
    if amount <= 0:
        raise DeskError("Enter the section 104 pool quantity.")
    return amount


def schedule_claims(root: Path, year: int) -> Dict[str, Any]:
    """The negligible-value schedule stored on this desk."""
    return negligible_schedule(negligible_claims(root), year)
