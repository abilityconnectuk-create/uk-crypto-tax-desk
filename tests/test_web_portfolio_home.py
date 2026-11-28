# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""The portfolio home page. Current prices are fetched only when asked."""

from __future__ import annotations

import json
import threading
from datetime import date
from decimal import Decimal
from http.server import ThreadingHTTPServer
from pathlib import Path
from typing import Dict
from urllib.request import urlopen

import pytest

from bittytax.web.position_book import pools_as_at
from bittytax.web.present import build_home
from bittytax.web.server import bind_server
from bittytax.web.spot_prices import refresh_current
from bittytax.web.store import Desk

ROOT = Path(__file__).resolve().parents[1]
SAMPLE = (ROOT / "examples" / "web-sample-koinly.csv").read_bytes()


def test_periods_tiles_allocation_and_an_as_at_balance(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    view = build_home(desk, 0, "all", "", "asset", "asc", today=date(2026, 11, 28))
    assert [item["id"] for item in view["periods"]] == ["1m", "1y", "ytd", "tax", "all"]
    assert [item["label"] for item in view["periods"]] == ["1M", "1Y", "YTD", "2026/27", "All"]
    tax = next(item for item in view["periods"] if item["id"] == "tax")
    assert tax["title"] == "Current UK tax year"
    assert view["cost"]
    assert "unrealised" in view and "realised" in view and "income" in view
    assert view["slices"]
    assert "donut" in view
    labels = [column["label"] for column in view["columns"]]
    assert labels == ["Asset", "Balance", "GBP value", "Cost basis", "Gain / loss", "24h"]
    earlier = build_home(
        desk, 0, "all", "", "asset", "asc", today=date(2026, 11, 28), as_at="2024-06-01"
    )
    btc = next(row for row in earlier["holdings"] if row["asset"] == "BTC")
    assert Decimal(btc["quantity"]) == Decimal(1)
    eth_only = build_home(desk, 0, "all", "ETH", "value", "desc", today=date(2026, 11, 28))
    assert [row["asset"] for row in eth_only["holdings"]] == ["ETH"]


def test_movers_use_the_cache_and_a_refresh_is_the_only_fetch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    desk = _desk(tmp_path)
    calls: list[tuple[str, str, str]] = []

    def fake(asset: str, day: str, source: str) -> Dict[str, str]:
        calls.append((asset, day, source))
        prices = {"2026-11-28": "110", "2026-11-27": "100", "2026-11-21": "80"}
        return {"price": prices[day], "source": "sample"}

    monkeypatch.setattr("bittytax.web.prices.quote_source", fake)
    refresh_current(desk.root, ["BTC"], date(2026, 11, 28))
    assert calls
    assert {day for _asset, day, _source in calls} == {"2026-11-28", "2026-11-27", "2026-11-21"}

    def boom(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("network")

    monkeypatch.setattr("bittytax.web.prices.quote_source", boom)
    view = build_home(desk, 0, "1y", "", "value", "desc", today=date(2026, 11, 28))
    assert view["movers"]["day"][0]["asset"] == "BTC"
    assert view["movers"]["day"][0]["percent"] == "+10.0%"
    assert view["movers"]["week"][0]["percent"] == "+37.5%"
    btc = next(row for row in view["holdings"] if row["asset"] == "BTC")
    assert btc["day_label"] == "+10.0%"
    assert (
        btc["value"] == f"{(Decimal(btc['quantity']) * Decimal('110')).quantize(Decimal('0.01'))}"
    )


def test_home_page_lists_the_portfolio_controls(tmp_path: Path) -> None:
    desk = _desk(tmp_path)
    (desk.root / "current-prices.json").write_text(
        json.dumps(
            {
                "BTC": {
                    "price": "110",
                    "price_24h": "100",
                    "price_7d": "80",
                    "at": "2026-11-28T00:00:00Z",
                }
            }
        )
        + "\n",
        encoding="utf-8",
    )
    page = _page(tmp_path)
    assert "Current UK tax year" in page
    assert "1M" in page and "1Y" in page and "YTD" in page and "All" in page
    assert "Top movers" in page
    assert "+10.0%" in page
    assert 'name="as_at"' in page
    assert "GBP value" in page
    assert "Nothing runs in the background" in page
    assert "Refresh prices" in page


def test_a_pool_replay_stops_on_the_as_at_date() -> None:
    rows = [
        {"timestamp": "2024-05-01", "buy_asset": "BTC", "buy_quantity": "1", "buy_value": "10"},
        {"timestamp": "2024-10-01", "sell_asset": "BTC", "sell_quantity": "0.25"},
    ]
    held = pools_as_at(rows, date(2024, 6, 1))
    assert held["BTC"]["quantity"] == Decimal(1)
    later = pools_as_at(rows, date(2024, 10, 2))
    assert later["BTC"]["quantity"] == Decimal("0.75")


def _desk(tmp_path: Path) -> Desk:
    desk = Desk(tmp_path)
    desk.import_bytes("web-sample-koinly.csv", SAMPLE)
    return desk


def _page(root: Path) -> str:
    httpd: ThreadingHTTPServer = bind_server(root, 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    port = httpd.server_address[1]
    try:
        with urlopen(f"http://127.0.0.1:{port}/", timeout=60) as response:
            return response.read().decode()
    finally:
        httpd.shutdown()
        thread.join(timeout=5)
        httpd.server_close()
