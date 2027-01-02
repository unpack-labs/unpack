"""What the server stores and answers about usage: each harness in its own units, which are never added together."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from server.app.analysis.compare import compare
from server.app.analysis.group import group_repo
from server.app.config import settings
from server.app.db import session_scope
from server.app.models import Session
from unpack_core.harnesses import HARNESSES

from .conftest import make_team
from .payload import rule_break, send, upload


def _claude(sid: str, *, tokens: int | None = 48_000, cost: int | None = 5_000, unit: str = "tokens", agent: str = "claude-code") -> dict[str, Any]:
    """An upload as a CLI will make it for a harness that doesn't count credits."""
    body = upload(rule_break(), sid=sid)
    figure = {"unit": unit, "amount": tokens, "basis": "unknown" if tokens is None else "exact"}
    body |= {"agent": agent, "summary": body["summary"] | {"credits": None, "usage": {"amounts": [figure]}}}
    for f in body["findings"]:
        f["cost"] = {"credits": None, "tokens": cost, "basis": "unknown" if cost is None else "upper_limit"}
    return body


async def _send(laptop: Any, body: dict[str, Any], sid: str = "sess_test") -> None:
    answer = await send(laptop, body, sid)
    assert answer.status_code == 200, answer.text


async def _setup(ana) -> Any:
    return await ana.laptop(await make_team("Shop", ana))


async def _page(ana) -> dict[str, Any]:
    [repo] = (await ana.web.get("/api/repos")).json()
    return (await ana.web.get(f"/api/repos/{repo['id']}")).json()


async def _group(ana) -> list[dict[str, Any]]:
    async with session_scope() as db:
        await group_repo(db, 1)
    return (await _page(ana))["issues"]


async def test_an_older_cli_that_sends_credits_can_still_upload(ana) -> None:
    laptop = await _setup(ana)
    body = upload(rule_break())
    assert "usage" not in body["summary"] and all("usage" not in f["cost"] for f in body["findings"]), "no new field in what is sent"
    await _send(laptop, body)
    assert (await laptop.post("/api/v1/credits", json={"days": {"2027-01-01": 1.5, "2026-12-31": 0}})).status_code == 204
    [row] = (await ana.web.get("/api/sessions")).json()["sessions"]
    assert row["credits"] == body["summary"]["credits"]
    assert [(a["unit"], a["amount"]) for a in row["usage"]["amounts"]] == [("credits", body["summary"]["credits"])]
    [device] = (await ana.web.get("/api/devices")).json()
    assert device["credits"] == {"2027-01-01": 1.5, "2026-12-31": 0}
    assert device["usage"]["2027-01-01"]["amounts"][0]["unit"] == "credits"


async def test_the_same_id_in_two_harnesses_is_two_sessions(ana) -> None:
    laptop = await _setup(ana)
    await _send(laptop, upload(rule_break()))
    await _send(laptop, _claude("sess_test"))
    async with session_scope() as db:
        assert sorted((await db.execute(select(Session.agent).where(Session.external_id == "sess_test"))).scalars()) == ["claude-code", "kiro"]


async def test_a_repository_with_two_harnesses_has_a_total_for_each(ana) -> None:
    laptop = await _setup(ana)
    for i in range(3):
        await _send(laptop, upload(rule_break(), sid=f"kiro{i}"), f"kiro{i}")
    alone = (await _page(ana))["last_30_days"]
    for i in range(3):
        await _send(laptop, _claude(f"claude{i}", tokens=1000), f"claude{i}")
    page = await _page(ana)
    both = page["last_30_days"]
    kiro, claude = both["totals"]
    assert (kiro["unit"], claude["unit"]) == ("credits", "tokens")
    assert (claude["amount"], claude["unknown"]) == (3000, 0)
    assert kiro == alone["totals"][0], "tokens change nothing about credits"
    for name in ("credits", "credits_unknown", "credits_per_completed"):
        assert both[name] == alone[name], name
    assert claude["per_completed"] == 1000 and kiro["per_completed"] == alone["credits_per_completed"]
    assert [t["unit"] for t in page["weeks"][-1]["totals"]] == ["credits", "tokens"]


async def test_a_figure_that_a_harness_does_not_give_is_unknown_in_its_unit(ana) -> None:
    laptop = await _setup(ana)
    body = _claude("claude1", cost=None)
    del body["summary"]["usage"]
    await _send(laptop, body, "claude1")
    [row] = (await ana.web.get("/api/sessions")).json()["sessions"]
    assert row["credits"] is None
    detail = (await ana.web.get(f"/api/sessions/{row['id']}")).json()
    for usage in (row["usage"], detail["findings"][0]["usage"]):
        assert [(a["unit"], a["amount"]) for a in usage["amounts"]] == [("tokens", None)]
    figures = (await _page(ana))["last_30_days"]
    assert (figures["totals"][0]["amount"], figures["totals"][0]["unknown"]) == (None, 1)
    assert figures["credits"] is None and figures["credits_unknown"] == 0, "a session without credits is not a credit figure that is missing"


async def test_cost_raises_the_level_only_where_the_unit_has_a_threshold(ana, monkeypatch) -> None:
    laptop = await _setup(ana)
    for i in range(settings.ISSUE_MIN_SESSIONS_COSTLY):
        await _send(laptop, _claude(f"claude{i}", cost=900_000, tokens=1_000_000), f"claude{i}")
    assert await _group(ana) == [], "without a threshold for tokens, no number of them makes a problem costly"
    monkeypatch.setattr(settings, "ISSUE_COSTLY_TOKENS", 1_000_000)
    [issue] = await _group(ana)
    assert issue["credits"] is None
    assert [(a["unit"], a["amount"], a["basis"]) for a in issue["usage"]["amounts"]] == [("tokens", 1_800_000, "at_most")]


async def test_a_problem_seen_in_both_harnesses_keeps_their_costs_apart(ana) -> None:
    laptop = await _setup(ana)
    kiro = upload(rule_break(), sid="kiro1")
    kiro["findings"][0]["cost"] = {"credits": 0.001, "tokens": None, "basis": "upper_limit"}
    await _send(laptop, kiro, "kiro1")
    for i in range(2):
        await _send(laptop, _claude(f"claude{i}", cost=100, tokens=400), f"claude{i}")
    [issue] = await _group(ana)
    credits, tokens = issue["usage"]["amounts"]
    assert (credits["unit"], tokens["unit"], tokens["amount"]) == ("credits", "tokens", 200)
    assert issue["credits"] == credits["amount"] < 1


async def test_sorting_by_cost_compares_only_the_same_unit(ana) -> None:
    laptop = await _setup(ana)
    for unit, cost in (("credits", None), ("tokens", 10)):
        for i in range(3):
            body = upload(rule_break(), sid=f"{unit}{i}") if unit == "credits" else _claude(f"{unit}{i}", cost=cost)
            if unit == "credits":
                body["findings"][0] |= {"target": "first", "data": {}, "cost": {"credits": 0.001, "tokens": None, "basis": "upper_limit"}}
            else:
                body["findings"][0] |= {"target": "second", "data": {}}
            await _send(laptop, body, f"{unit}{i}")
    issues = await _group(ana)
    assert [i["usage"]["amounts"][0]["unit"] for i in issues] == ["credits", "tokens"], "30 tokens are not more than 0.003 credits"


def _rows(unit: str, agent: str, amount: float, hits: int) -> list[dict[str, Any]]:
    usage = {"amounts": [{"unit": unit, "amount": amount, "basis": "exact"}]}
    return [{"hit": i < hits, "agent": agent, "model": "m", "kind": "changes files", "outcome": "verified", "usage": usage, "turns": 2,
             "corrections": 0, "failed_calls": 0, "others": {}} for i in range(3)]


def test_a_comparison_before_and_after_a_fix_never_mixes_units() -> None:
    result = compare(_rows("credits", "kiro", 2, 3) + _rows("tokens", "claude-code", 1000, 3),
                     _rows("credits", "kiro", 1, 0) + _rows("tokens", "claude-code", 400, 0))
    assert [(p["unit"], p["amount"]) for p in result["before"]["per_completed"]] == [("credits", 2), ("tokens", 1000)]
    assert [(p["unit"], p["amount"]) for p in result["after"]["per_completed"]] == [("credits", 1), ("tokens", 400)]
    assert (result["before"]["credits_per_completed"], result["after"]["credits_per_completed"]) == (2, 1)


def test_a_unit_that_only_one_side_has_is_not_compared_with_another() -> None:
    result = compare(_rows("credits", "kiro", 2, 3), _rows("tokens", "claude-code", 400, 0))
    assert [p["unit"] for p in result["before"]["per_completed"]] == ["credits"]
    assert [p["unit"] for p in result["after"]["per_completed"]] == ["tokens"]
    assert result["after"]["credits_per_completed"] is None


async def test_the_website_gets_the_description_of_each_harness(ana) -> None:
    answer = (await ana.web.get("/api/harnesses")).json()
    assert [h["id"] for h in answer] == list(HARNESSES) == ["kiro", "claude-code"]
    assert answer[1]["unit"]["id"] == "tokens" and answer[1]["words"]["rule_file"] == "CLAUDE.md"
