# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Years, what changed, decisions, reminders, drill-down and the backup command (made-up desk)."""

from __future__ import annotations

import threading
from datetime import date
from pathlib import Path
from typing import Any, Dict, List

from test_web_desk import _Browser

from bittytax.web import backup
from bittytax.web.extras_http import _walk, reminders
from bittytax.web.server import bind_server


def _browser(root: Path) -> Any:
    httpd = bind_server(root, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, _Browser(f"http://127.0.0.1:{int(httpd.server_address[1])}")


def test_new_pages_open_on_an_empty_desk(tmp_path: Path) -> None:
    httpd, browser = _browser(tmp_path)
    try:
        assert "Years at a glance" in browser.get("/years")
        assert "has not been marked done yet" in browser.get("/changes?tax_year=2027")
        assert "Decisions log" in browser.get("/decisions")
        assert "nothing is sent anywhere" in browser.get("/reminders")
        drill = browser.get("/drill?tax_year=2027")
        assert "Disposals add up to £0.00" in drill
        about = browser.get("/about")
        for link in ("/years", "/changes", "/drill", "/decisions", "/reminders"):
            assert f'href="{link}"' in about
        assert 'action="/transactions" role="search"' in about
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_reminder_states_follow_the_date() -> None:
    found = {row["what"]: row for row in reminders(date(2027, 1, 1))}
    filing = found["2025/26 Self Assessment online return"]
    assert filing["date"] == "2027-01-31" and filing["state"] == "soon" and filing["days"] == "30"
    assert found["2025/26 capital loss claim (if any)"]["date"] == "2030-04-05"
    assert found["2025/26 capital loss claim (if any)"]["state"] == "later"
    assert found["2024/25 Self Assessment online return"]["state"] == "past"


def test_decisions_walk_finds_nested_entries() -> None:
    rules: Dict[str, Any] = {
        "mappings": [
            {"name": "x", "decided_by": "Mark", "decided": "2026-11-30", "confirmed": False},
            {"name": "y"},
        ],
        "rate": {"decided_by": "Tilly", "words": "Made-up\n  words"},
    }
    found: List[Dict[str, str]] = []
    _walk(rules, [], "2026/27", found)
    assert [row["rule"] for row in found] == ["mappings.0", "rate"]
    assert found[0]["confirmed"] == "no" and found[1]["words"] == "Made-up words"


def test_backup_command_round_trip(tmp_path: Path, capsys: Any) -> None:
    (tmp_path / "settings.json").write_text('{"made_up": 1}', encoding="utf-8")
    assert backup.main(["now", "--data-dir", str(tmp_path)]) == 0
    name = capsys.readouterr().out.strip()
    (tmp_path / "settings.json").write_text('{"made_up": 2}', encoding="utf-8")
    backup.main(["list", "--data-dir", str(tmp_path)])
    assert name in capsys.readouterr().out
    backup.main(["restore", name, "--data-dir", str(tmp_path)])
    assert "kept as" in capsys.readouterr().out
    assert (tmp_path / "settings.json").read_text(encoding="utf-8") == '{"made_up": 1}'
