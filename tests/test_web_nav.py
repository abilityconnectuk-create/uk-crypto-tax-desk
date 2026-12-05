# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Grouped sidebar links and the pages Mark can hide (made-up desk)."""

from __future__ import annotations

import threading
from pathlib import Path

from test_web_desk import _Browser

from bittytax.web.nav import GROUPS, clean_hidden, groups
from bittytax.web.server import bind_server


def test_four_groups_and_every_link_once() -> None:
    assert [title for title, _links in GROUPS] == ["Tax year", "Data in", "Checks", "Desk admin"]
    paths = [link[0] for _title, links in GROUPS for link in links]
    assert len(paths) == len(set(paths))


def test_hidden_pages_drop_out_unless_open() -> None:
    shown = [link["section"] for group in groups(["nfts", "spam"], "") for link in group["links"]]
    assert "nfts" not in shown and "spam" not in shown and "ready" in shown
    while_open = groups(["nfts"], "nfts")
    assert any(link["current"] for group in while_open for link in group["links"])
    assert clean_hidden(["ready", "spam", "nfts"]) == ["nfts", "spam"]


def test_settings_hide_a_page_from_the_sidebar(tmp_path: Path) -> None:
    httpd = bind_server(tmp_path, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    browser = _Browser(f"http://127.0.0.1:{int(httpd.server_address[1])}")
    try:
        page = browser.get("/about")
        assert 'class="nav-group">Desk admin' in page and 'href="/nfts"' in page
        browser.post_form(
            "/settings/save",
            {
                "settings_action": "display",
                "number_format": "1,234.56",
                "time_format": "24-hour",
                "hide_nfts": "yes",
            },
        )
        assert 'href="/nfts"' not in browser.get("/about")
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_basis_badge_names_the_figures(tmp_path: Path) -> None:
    # pylint: disable=import-outside-toplevel
    from test_web_koinly_reports import _make_pack

    from bittytax.web.koinly_mirror import basis_name

    assert basis_name(tmp_path, 2025) == "Desk engine"
    _make_pack(tmp_path)
    assert basis_name(tmp_path, 2025) == "Koinly-matching"
    assert basis_name(tmp_path, 2027) == "Desk engine"
    httpd = bind_server(tmp_path, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    browser = _Browser(f"http://127.0.0.1:{int(httpd.server_address[1])}")
    try:
        page = browser.get("/reports?tax_year=2025")
        assert "basis-badge is-koinly" in page and 'class="icon-btn text-btn"' in page
    finally:
        httpd.shutdown()
        httpd.server_close()
