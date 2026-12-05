# -*- coding: utf-8 -*-
# Fork of BittyTax (AGPL-3.0). See LICENSE.
"""Tests for :mod:`bittytax.web.healthcheck`.

Every test injects fake steps through ``step_factory`` so that no real
:class:`~bittytax.web.store.Desk` is ever constructed.  Live data is made up
and written into a ``tmp_path`` live root; the state directory lives outside
that root except in the final test, which exercises the default location.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Dict, List

import pytest

from bittytax.web import healthcheck
from bittytax.web.healthcheck import Context, Step

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_live_root(root: Path) -> Dict[str, bytes]:
    """Create made-up live files under ``root`` and return their bytes."""
    root.mkdir(parents=True, exist_ok=True)
    contents = {
        "ledger.json": b'{"made_up": true, "entries": []}\n',
        "effective-records.csv": b"date,kind,amount\n2025-01-01,buy,1.0\n",
        "reclassifications.jsonl": b'{"made_up": "reclass"}\n',
    }
    for name, data in contents.items():
        (root / name).write_bytes(data)
    return contents


def _read_live(root: Path) -> Dict[str, bytes]:
    """Return the bytes of each live file under ``root``."""
    return {name: (root / name).read_bytes() for name in healthcheck.LIVE_FILES}


def _fake_step(key: str, calls: List[str], result: Dict[str, object] | None = None) -> Step:
    """Build a step that records its key in ``calls`` and returns ``result``."""

    def _run(ctx: Context) -> Dict[str, object]:
        del ctx
        calls.append(key)
        return dict(result) if result is not None else {"ok": True}

    return Step(key, _run)


def _three_steps(calls: List[str]) -> Callable[[int], List[Step]]:
    """Return a ``step_factory`` yielding three always-successful steps."""

    def factory(year: int) -> List[Step]:
        del year
        return [_fake_step("alpha", calls), _fake_step("beta", calls), _fake_step("gamma", calls)]

    return factory


def _load_state(state_dir: Path) -> Dict[str, Any]:
    """Read the persisted state file."""
    return json.loads((state_dir / "state.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# 1. Fresh run writes state and leaves live files untouched
# ---------------------------------------------------------------------------


def test_fresh_run_writes_state_and_leaves_live_untouched(tmp_path: Path) -> None:
    """A clean run records every step as done and keeps live bytes identical."""
    live_root = tmp_path / "live"
    before = _make_live_root(live_root)
    state_dir = tmp_path / "state"
    calls: List[str] = []

    state = healthcheck.run(
        live_root,
        [2025],
        state_dir,
        step_factory=_three_steps(calls),
    )

    assert calls == ["alpha", "beta", "gamma"]
    assert state["ok"] is True
    assert state["live_unchanged"] is True
    assert set(state["done"]) == {"2025:alpha", "2025:beta", "2025:gamma"}
    assert not state["failed"]

    persisted = _load_state(state_dir)
    assert persisted["ok"] is True
    assert persisted["live_unchanged"] is True
    assert set(persisted["done"]) == {"2025:alpha", "2025:beta", "2025:gamma"}

    assert _read_live(live_root) == before


# ---------------------------------------------------------------------------
# 2. Resume skips steps already done
# ---------------------------------------------------------------------------


def test_resume_skips_done_steps_and_keeps_results(tmp_path: Path) -> None:
    """A resumed run only executes the failed step and those after it."""
    live_root = tmp_path / "live"
    _make_live_root(live_root)
    state_dir = tmp_path / "state"

    first_calls: List[str] = []

    def first_factory(year: int) -> List[Step]:
        del year

        def boom(ctx: Context) -> Dict[str, object]:
            del ctx
            first_calls.append("beta")
            raise RuntimeError("made-up failure")

        return [
            _fake_step("alpha", first_calls, {"ok": True, "marker": "kept"}),
            Step("beta", boom),
            _fake_step("gamma", first_calls),
        ]

    first_state = healthcheck.run(live_root, [2025], state_dir, step_factory=first_factory)
    assert first_calls == ["alpha", "beta"]
    assert "2025:alpha" in first_state["done"]
    assert "2025:beta" in first_state["failed"]
    assert "2025:gamma" not in first_state["done"]
    assert first_state["ok"] is False

    second_calls: List[str] = []
    second_state = healthcheck.run(
        live_root,
        [2025],
        state_dir,
        resume=True,
        step_factory=_three_steps(second_calls),
    )

    assert second_calls == ["beta", "gamma"]
    assert second_state["done"]["2025:alpha"]["marker"] == "kept"
    assert "2025:beta" in second_state["done"]
    assert "2025:gamma" in second_state["done"]
    assert not second_state["failed"]
    assert second_state["ok"] is True


# ---------------------------------------------------------------------------
# 3. A failed step is recorded under "failed" and the work copy is kept
# ---------------------------------------------------------------------------


def test_failed_step_is_not_done_and_work_copy_kept(tmp_path: Path) -> None:
    """A step that returns a failure lands in "failed" and the work copy survives."""
    live_root = tmp_path / "live"
    _make_live_root(live_root)
    state_dir = tmp_path / "state"
    calls: List[str] = []

    def factory(year: int) -> List[Step]:
        del year
        return [
            _fake_step("alpha", calls),
            _fake_step("beta", calls, {"ok": False, "reason": "made-up"}),
            _fake_step("gamma", calls),
        ]

    state = healthcheck.run(live_root, [2025], state_dir, step_factory=factory)

    assert "2025:beta" in state["failed"]
    assert "2025:beta" not in state["done"]
    assert state["failed"]["2025:beta"]["reason"] == "made-up"
    assert state["ok"] is False
    assert (state_dir / "work").is_dir()


# ---------------------------------------------------------------------------
# 4. In-place step that modifies a live file is detected
# ---------------------------------------------------------------------------


def test_in_place_modification_marks_live_changed(tmp_path: Path) -> None:
    """With use_copy=False a step writing to the live root fails the check."""
    live_root = tmp_path / "live"
    _make_live_root(live_root)
    state_dir = tmp_path / "state"

    def factory(year: int) -> List[Step]:
        del year

        def scribble(ctx: Context) -> Dict[str, object]:
            (ctx.root / "ledger.json").write_bytes(b'{"tampered": true}\n')
            return {"ok": True}

        return [Step("scribble", scribble)]

    state = healthcheck.run(
        live_root,
        [2025],
        state_dir,
        use_copy=False,
        step_factory=factory,
    )

    assert state["live_unchanged"] is False
    assert state["ok"] is False


# ---------------------------------------------------------------------------
# 5. With use_copy=True writes go to the work copy only
# ---------------------------------------------------------------------------


def test_use_copy_isolates_writes_from_live(tmp_path: Path) -> None:
    """A step writing to the working ledger leaves the live file alone."""
    live_root = tmp_path / "live"
    before = _make_live_root(live_root)
    state_dir = tmp_path / "state"

    def factory(year: int) -> List[Step]:
        del year

        def scribble(ctx: Context) -> Dict[str, object]:
            (ctx.root / "ledger.json").write_bytes(b'{"work_only": true}\n')
            return {"ok": True}

        return [Step("scribble", scribble)]

    state = healthcheck.run(live_root, [2025], state_dir, use_copy=True, step_factory=factory)

    assert state["live_unchanged"] is True
    assert state["ok"] is True
    assert (live_root / "ledger.json").read_bytes() == before["ledger.json"]


# ---------------------------------------------------------------------------
# 6. main returns 1 on failure and 0 on success
# ---------------------------------------------------------------------------


def test_main_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """``main`` maps a failed run to 1 and a clean run to 0."""
    live_root = tmp_path / "live"
    _make_live_root(live_root)
    state_dir = tmp_path / "state"

    def failing_factory(year: int) -> List[Step]:
        del year
        return [Step("bad", lambda ctx: {"ok": False})]

    monkeypatch.setattr(healthcheck, "steps_for", failing_factory)
    argv = [
        "--data-dir",
        str(live_root),
        "--years",
        "2025",
        "--state-dir",
        str(state_dir),
    ]
    assert healthcheck.main(argv) == 1

    def passing_factory(year: int) -> List[Step]:
        del year
        return [Step("good", lambda ctx: {"ok": True})]

    monkeypatch.setattr(healthcheck, "steps_for", passing_factory)
    assert healthcheck.main(argv) == 0


# ---------------------------------------------------------------------------
# 7. Default state folder inside the live root works with use_copy=True
# ---------------------------------------------------------------------------


def test_default_state_dir_inside_live_root(tmp_path: Path) -> None:
    """The default state folder inside the live root is not copied into work."""
    live_root = tmp_path / "live"
    _make_live_root(live_root)
    state_dir = live_root / "healthcheck"
    calls: List[str] = []

    state = healthcheck.run(
        live_root,
        [2025],
        state_dir,
        use_copy=True,
        step_factory=_three_steps(calls),
    )

    assert state["ok"] is True
    assert calls == ["alpha", "beta", "gamma"]
    assert (state_dir / "state.json").is_file()
    # The work copy is removed on success, so re-run with a failing step to
    # inspect it and confirm no nested check folder was copied.
    calls.clear()

    def failing_factory(year: int) -> List[Step]:
        del year
        return [_fake_step("alpha", calls, {"ok": False})]

    healthcheck.run(
        live_root,
        [2025],
        state_dir,
        use_copy=True,
        step_factory=failing_factory,
    )
    work = state_dir / "work"
    assert work.is_dir()
    assert not (work / "healthcheck").exists()
    assert (work / "ledger.json").is_file()


def test_real_steps_on_a_made_up_ledger(tmp_path: Path) -> None:
    """The real steps run on the made-up sample ledger and leave the live files alone."""
    from test_web_desk import (  # pylint: disable=import-outside-toplevel
        SAMPLE,
        _desk,
        _seed_price_cache,
    )

    _seed_price_cache()
    live = tmp_path / "live"
    _desk(live).import_bytes(SAMPLE.name, SAMPLE.read_bytes())
    before = healthcheck.file_stats(live)
    state = healthcheck.run(live, [2026], tmp_path / "state")
    assert state["live_unchanged"] is True
    assert healthcheck.file_stats(live) == before
    assert "2026:report" in state["done"]
    assert "2026:downloads" in state["done"], state["failed"]
    assert state["ok"] is True, state["failed"]


def test_copy_leaves_out_uploads_backups_and_the_state_folder(tmp_path: Path) -> None:
    live = tmp_path / "live"
    _make_live_root(live)
    for name in ("raw/imp1/made-up.csv", "backups/made-up.btbk", "report-cache/2025-x.json"):
        (live / name).parent.mkdir(parents=True, exist_ok=True)
        (live / name).write_text("made up", encoding="utf-8")
    (live / "backup.key").write_text("made up", encoding="utf-8")
    state = live / "koinly-mirror" / "check"
    state.mkdir(parents=True)
    work = tmp_path / "work"
    healthcheck.copy_needed(live, work, state)
    assert (work / "ledger.json").is_file() and (work / "report-cache" / "2025-x.json").is_file()
    assert not (work / "raw").exists() and not (work / "backups").exists()
    assert not (work / "backup.key").exists() and not (work / "koinly-mirror" / "check").exists()


def test_default_state_folder_is_outside_the_data_folder() -> None:
    folder = healthcheck.default_state_dir()
    assert ".uk-crypto-tax-desk" not in folder.parts


def test_one_desk_is_shared_across_years(tmp_path: Path) -> None:
    live = tmp_path / "live"
    _make_live_root(live)
    seen: List[int] = []

    def remember(ctx: Context) -> Dict[str, Any]:
        if ctx.desk is None:
            ctx.desk = object()
        seen.append(id(ctx.desk))
        return {"ok": True}

    healthcheck.run(
        live, [2025, 2026], tmp_path / "state", step_factory=lambda _y: [Step("x", remember)]
    )
    assert len(seen) == 2 and seen[0] == seen[1]
