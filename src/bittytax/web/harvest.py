# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""A read-only look at what a sale would do to the section 104 pool.

The page does not place an order and it does not write a disposal. Same-day
and 30-day acquisitions are listed. They are not a new tax rule.
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from ..config import config
from .losses import claim_deadline, deadline_warning
from .position_book import (
    fiat_codes,
    nft_names,
    pools_as_at,
    quantity_text,
    stem,
    to_decimal,
    variants,
)
from .prices import latest_unit_prices
from .report_io import pence
from .rules import parameter
from .spot_prices import load_current
from .taxyear import tax_year_containing

_PENCE = Decimal("0.01")
_KEY = re.compile(r"[^A-Za-z0-9]+")
_WARNINGS = (
    "Same-day matching (section 105) and the 30-day bed and breakfast rule "
    "(section 106A) apply across all wallets and across 5 April.",
    "Buying back through a spouse is not matched, because a spouse is a different person. "
    "Section 58 and the section 16A anti-avoidance rule may still deny the loss.",
    "Each token has its own pool. An unclear wrapped or bridged variant is warned "
    "as if it were the same token. The pools stay separate.",
    "Brought-forward losses only reduce gains down to the annual exempt amount. "
    "They do not reduce gains below that amount.",
    "A loss has to be claimed within four years of 5 April.",
    "Futures losses do not offset capital gains.",
    "Losses on disposals to connected persons are ring-fenced to that person.",
    "This view is read-only. It places no orders.",
)


def harvest_view(
    desk: Any,
    today: date,
    amounts: Optional[Mapping[str, str]] = None,
    on: Optional[date] = None,
) -> Dict[str, Any]:
    """One row per fungible token, with the acquisitions a sale on ``on`` would match."""
    sale_day = on or today
    year = tax_year_containing(sale_day)
    rows = list(desk.all_rows())
    pools = pools_as_at(rows, sale_day)
    prices = _prices(desk)
    names = [asset for asset in pools if asset not in nft_names(rows)]
    chosen = amounts or {}
    deadline = claim_deadline(year)
    allowance = parameter(year, "annual_exempt_amount")
    packed = [_row(asset, pools, names, rows, prices, sale_day, chosen) for asset in sorted(names)]
    return {
        "sale_day": sale_day.isoformat(),
        "tax_year": year,
        "label": config.format_tax_year(year),
        "allowance": allowance,
        "deadline": deadline,
        "deadline_state": deadline_warning(deadline, today) if deadline else "",
        "warnings": list(_WARNINGS),
        "rows": packed,
        "read_only": True,
        "banner": "AWAITING TAX REVIEW",
        "note": (
            "The cost is the section 104 pool replayed to the sale date. "
            "Same-day acquisitions are matched first, then acquisitions in the next 30 days. "
            "This is not a filed figure."
        ),
    }


def _row(
    asset: str,
    pools: Mapping[str, Mapping[str, Decimal]],
    names: Sequence[str],
    rows: Sequence[Mapping[str, Any]],
    prices: Mapping[str, str],
    sale_day: date,
    amounts: Mapping[str, str],
) -> Dict[str, Any]:
    slot = pools[asset]
    balance = slot["quantity"]
    cost = slot["cost"]
    price = prices.get(asset, "")
    key = _key(asset, names)
    amount, clamped = _amount(amounts.get(key, ""), balance)
    value, gain = _value(balance, cost, price)
    buys = _acquisitions(rows, asset, variants(asset, list(pools) + _bought(rows)))
    matches, matched_cost, pool_left = _allocate(buys, amount, sale_day)
    simulated, proceeds, pool_cost = _simulated(
        amount, price, cost, balance, matched_cost, pool_left
    )
    return {
        "asset": asset,
        "key": key,
        "balance": quantity_text(balance),
        "price": price or "No price",
        "value": value,
        "cost": pence(cost),
        "gain": gain,
        "amount": quantity_text(amount),
        "clamped": clamped,
        "proceeds": proceeds,
        "matched_cost": matched_cost,
        "pool_cost_used": pool_cost,
        "pool_quantity": quantity_text(pool_left),
        "matched_quantity": quantity_text(amount - pool_left),
        "simulated_gain": simulated,
        "variant_warning": bool(variants(asset, list(pools) + _bought(rows))),
        "matches": matches,
    }


def _prices(desk: Any) -> Dict[str, str]:
    found = dict(latest_unit_prices(desk))
    for asset, entry in load_current(desk.root).items():
        if entry.get("price"):
            found[asset] = entry["price"]
    return found


def _value(balance: Decimal, cost: Decimal, price: str) -> Tuple[str, str]:
    if not price:
        return "No price", "No price"
    amount = (balance * to_decimal(price)).quantize(_PENCE)
    return f"{amount}", f"{(amount - cost).quantize(_PENCE)}"


def _amount(text: str, balance: Decimal) -> Tuple[Decimal, str]:
    if not str(text).strip():
        return balance, ""
    asked = to_decimal(text)
    if asked <= 0:
        return balance, ""
    if asked > balance:
        return balance, "The amount is larger than the balance, so the whole balance is used."
    return asked, ""


def _acquisitions(
    rows: Sequence[Mapping[str, Any]], asset: str, family: Sequence[str]
) -> List[Dict[str, Any]]:
    wanted = {asset, *family}
    fiat = fiat_codes()
    found = []
    for row in rows:
        buy = str(row.get("buy_asset") or "")
        sell = str(row.get("sell_asset") or "")
        if buy not in wanted or buy.upper() in fiat:
            continue
        if sell and sell.upper() == buy.upper():
            continue
        quantity = to_decimal(row.get("buy_quantity"))
        when = _on(row)
        if quantity <= 0 or when is None:
            continue
        found.append(
            {
                "day": when,
                "asset": buy,
                "wallet": str(row.get("wallet") or ""),
                "quantity": quantity,
                "cost": to_decimal(row.get("buy_value")) + to_decimal(row.get("fee_value")),
                "variant": buy != asset,
            }
        )
    return found


def _allocate(
    buys: Sequence[Mapping[str, Any]], amount: Decimal, sale_day: date
) -> Tuple[List[Dict[str, str]], str, Decimal]:
    ordered = sorted(buys, key=_rank(sale_day))
    left = amount
    matched_cost = Decimal(0)
    shown = []
    for buy in ordered:
        if left <= 0:
            break
        if not _in_window(sale_day, buy["day"]):
            continue
        take = min(left, buy["quantity"])
        if take <= 0:
            continue
        unit = buy["cost"] / buy["quantity"] if buy["quantity"] else Decimal(0)
        matched_cost += take * unit
        left -= take
        shown.append(_match_line(buy, take, sale_day))
    return shown, pence(matched_cost), left


def _match_line(buy: Mapping[str, Any], take: Decimal, sale_day: date) -> Dict[str, str]:
    same_day = buy["day"] == sale_day
    notes = []
    if buy["variant"]:
        notes.append(
            "Unclear wrapped or bridged variant. Treated as the same token for this warning."
        )
    if not same_day and _crosses_tax_year_end(sale_day, buy["day"]):
        notes.append("The 30-day window crosses 5 April.")
    return {
        "date": buy["day"].isoformat(),
        "wallet": str(buy["wallet"]),
        "asset": str(buy["asset"]),
        "quantity": quantity_text(buy["quantity"]),
        "taken": quantity_text(take),
        "rule": "Same-day (section 105)" if same_day else "30-day (section 106A)",
        "note": " ".join(notes),
    }


def _simulated(
    amount: Decimal,
    price: str,
    cost: Decimal,
    balance: Decimal,
    matched_cost: str,
    pool_left: Decimal,
) -> Tuple[str, str, str]:
    if not price:
        return "No price", "No price", "No price"
    proceeds = (amount * to_decimal(price)).quantize(_PENCE)
    pool_unit = cost / balance if balance else Decimal(0)
    pool_cost = (pool_left * pool_unit).quantize(_PENCE)
    gain = proceeds - to_decimal(matched_cost) - pool_cost
    return f"{gain.quantize(_PENCE)}", f"{proceeds}", f"{pool_cost}"


def _rank(sale_day: date) -> Callable[[Mapping[str, Any]], tuple]:
    def key(buy: Mapping[str, Any]) -> tuple:
        if buy["day"] == sale_day:
            group = 0 if not buy["variant"] else 1
        elif _in_window(sale_day, buy["day"]):
            group = 2 if not buy["variant"] else 3
        else:
            group = 9
        return (group, buy["day"].isoformat(), str(buy["asset"]), str(buy["wallet"]))

    return key


def _in_window(sale_day: date, buy_day: date) -> bool:
    return sale_day <= buy_day <= sale_day + timedelta(days=30)


def _crosses_tax_year_end(sale_day: date, buy_day: date) -> bool:
    year = sale_day.year
    for ending in (date(year, 4, 5), date(year + 1, 4, 5)):
        if sale_day <= ending <= buy_day:
            return True
    return False


def _bought(rows: Sequence[Mapping[str, Any]]) -> List[str]:
    found = []
    for row in rows:
        asset = str(row.get("buy_asset") or "")
        if asset and asset not in found:
            found.append(asset)
    return found


def _key(asset: str, names: Sequence[str]) -> str:
    base = _KEY.sub("_", asset).strip("_") or "asset"
    if sum(1 for name in names if (_KEY.sub("_", name).strip("_") or "asset") == base) < 2:
        return base
    return f"{base}_{stem(asset)}"


def _on(row: Mapping[str, Any]) -> Optional[date]:
    text = str(row.get("date") or row.get("timestamp") or "")[:10]
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None
