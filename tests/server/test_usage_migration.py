"""The move of stored credits into the common format of usage, on a database with data: up, down and up again."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg2
import pytest

from server.app.config import settings
from server.app.security import encrypt

from .conftest import _TEST_DB

ROOT = Path(__file__).parents[2]
DB = f"{_TEST_DB}_migration"
BEFORE, AFTER = "a1b2c3d4e5f7", "a2c3e4f5b6d8"
FIGURES = {  # what a Kiro user has: table -> column, and the values by row
    "sessions": {1: 1.2345678901, 2: 0.0, 3: None},
    "findings": {1: 0.25, 2: None},
    "issues": {1: 3.5, 2: None},
    "devices": {1: {"2027-01-01": 12.75, "2026-12-31": 0}, 2: None, 3: {}},
}


def _connect(name: str) -> Any:
    conn = psycopg2.connect(host="localhost", port=5432, user="unpack", password="unpackpass", dbname=name)
    conn.autocommit = True
    return conn


def _run(sql: str, *values: Any) -> list[tuple]:
    conn = _connect(DB)
    try:
        with conn.cursor() as cur:
            cur.execute(sql, values)
            return cur.fetchall() if cur.description else []
    finally:
        conn.close()


def _alembic(*args: str) -> None:
    env = os.environ | {"DATABASE_URL": f"postgresql://unpack:unpackpass@localhost:5432/{DB}", "TOKEN_ENCRYPTION_KEY": settings.TOKEN_ENCRYPTION_KEY}
    done = subprocess.run([sys.executable, "-m", "alembic", "-c", "server/alembic.ini", *args], cwd=ROOT, env=env, capture_output=True, text=True, check=False)
    assert done.returncode == 0, done.stderr


@pytest.fixture
def database() -> Iterator[None]:
    admin = _connect("postgres")
    with admin.cursor() as cur:
        cur.execute(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)')
        cur.execute(f'CREATE DATABASE "{DB}"')
    try:
        _alembic("upgrade", BEFORE)
        yield
    finally:
        with admin.cursor() as cur:
            cur.execute(f'DROP DATABASE IF EXISTS "{DB}" WITH (FORCE)')
        admin.close()


def _fill() -> None:
    _run("INSERT INTO users (id, github_id, login) VALUES (1, 1, 'ana')")
    _run("INSERT INTO teams (id, public_id, name) VALUES (1, 't', 'Shop')")
    _run("INSERT INTO repos (id, public_id, team_id, owner, name, default_branch) VALUES (1, 'r', 1, 'acme', 'shop', 'main')")
    for i, n in FIGURES["sessions"].items():
        _run("INSERT INTO sessions (id, public_id, user_id, team_id, repo_id, external_id, agent, revision, started_at, summary, outcome, credits, "
             "capture_mode, finished, imported, ai, model, turns, corrections, tool_calls, failed_calls, problems, versions) "
             "VALUES (%s, %s, 1, 1, 1, %s, 'kiro', 1, now(), %s, 'unknown', %s, 'full', true, false, 'off', 'm', 1, 0, 0, 0, 0, '{}')", i, f"s{i}", f"sess_{i}", psycopg2.Binary(encrypt(b"{}")), n)
    for i, n in FIGURES["findings"].items():
        cost = {"credits": n, "tokens": None, "basis": "unknown" if n is None else "upper_limit"}
        _run("INSERT INTO findings (id, public_id, session_id, repo_id, key, type, severity, confidence, verdict, credits, group_key, body) "
             "VALUES (%s, %s, 1, 1, %s, 'rule_broken', 'problem', 'measured', 'not_reviewed', %s, 'g', %s)",
             i, f"f{i}", f"k{i}", n, psycopg2.Binary(encrypt(json.dumps({"cost": cost}).encode())))
    for i, n in FIGURES["issues"].items():
        _run("INSERT INTO issues (id, public_id, repo_id, group_key, type, title, target, credits, first_seen, last_seen, status, sessions, people) "
             "VALUES (%s, %s, 1, %s, 'rule_broken', %s, %s, %s, now(), now(), 'open', 3, 1)", i, f"i{i}", f"g{i}", psycopg2.Binary(b"x"), psycopg2.Binary(b"x"), n)
    for i, days in FIGURES["devices"].items():
        _run("INSERT INTO devices (id, public_id, user_id, name, os, cli_version, revoked_why, credits) VALUES (%s, %s, 1, 'laptop', '', '', '', %s)",
             i, f"d{i}", None if days is None else json.dumps(days))


def _credits() -> dict[str, dict[int, Any]]:
    return {table: dict(_run(f"SELECT id, credits FROM {table} ORDER BY id")) for table in FIGURES}


def _amounts(usage: dict[str, Any]) -> list[tuple]:
    return [(a["unit"], a["amount"], a["basis"]) for a in usage["amounts"]]


def _check_usage() -> None:
    usage = {table: dict(_run(f"SELECT id, usage FROM {table} ORDER BY id")) for table in FIGURES}
    assert {i: _amounts(u) for i, u in usage["sessions"].items()} == {
        1: [("credits", 1.2345678901, "exact")], 2: [("credits", 0, "exact")], 3: [("credits", None, "unknown")]}
    assert {i: _amounts(u) for i, u in usage["findings"].items()} == {1: [("credits", 0.25, "at_most")], 2: [("credits", None, "unknown")]}
    assert _amounts(usage["issues"][1]) == [("credits", 3.5, "unknown")] and usage["issues"][2] is None
    assert {day: _amounts(u) for day, u in usage["devices"][1].items()} == {
        "2027-01-01": [("credits", 12.75, "exact")], "2026-12-31": [("credits", 0, "exact")]}
    assert usage["devices"][2] is None and usage["devices"][3] == {}


def test_up_down_and_up_again_keeps_every_figure(database) -> None:
    _fill()
    assert _credits() == FIGURES
    _alembic("upgrade", AFTER)
    _check_usage()
    _alembic("downgrade", BEFORE)
    assert _credits() == FIGURES
    _alembic("upgrade", AFTER)
    _check_usage()
    _alembic("upgrade", "head")
    _alembic("check")  # the models and the migrations agree
