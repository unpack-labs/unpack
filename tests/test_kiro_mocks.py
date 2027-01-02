"""The recorded Kiro sessions (tests/mocks/recordings/kiro) are cleaned: no address, key, host, path, API id, tool call id or system prompt is left.

A failure means a recording holds private data or was cleaned differently. See tests/mocks/recordings/kiro/README.md for the rules."""

from __future__ import annotations

import json
import re
from pathlib import Path

RECORDED = Path(__file__).parent / "mocks" / "recordings" / "kiro"

PRIVATE = re.compile(
    r"(?i)"
    r"[\w.+-]+@(?!example\.invalid)[\w-]+\.[\w.]+"  # an email address that is not made up
    r"|https?://"  # a web address (the cleaned files have none)
    r"|(?<![\w/])/(?:Users|root|tmp|var|opt|srv|Volumes)(?:/|\b)"  # paths of the machine the sessions were recorded on
    r"|/home/(?!ana\b)\w+|/work/(?!ana\b)\w+"  # only the made-up home and work folders are allowed
    r"|(?<![a-z0-9_-])sk-[a-z0-9_-]{8,}|ghp_\w{8,}|eyj[a-z0-9_.-]{10,}|akia[0-9a-z]{12,}"  # keys and tokens
    r"|bearer [a-z0-9]|api[_-]?key\s*[=:]\s*\S|password\s*[=:]"  # keys in text
    r"|builder id|awsapps"  # the sign-in of the recording machine
    r"|kiro - system prompt|kiro is available through|you are kiro"  # the start of the system prompt
    r"|<session_context>"  # the context block that Kiro writes at the start of each session
    r"|(?<![a-z0-9])call_(?!0{8,}\d*\b)[a-z0-9]{16,}"  # tool call ids, also inside run_command_call_; only call_0000... is allowed
)

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
MADE_UP_ID = "00000000-0000-4000-8000-"
MADE_UP_WORKSPACE = "1a2b3c4d5e6f7a8b"
SESSION_DIR = re.compile(r"sess_[0-9a-f-]{36}")


def recorded_files() -> list[Path]:
    return sorted(p for p in RECORDED.rglob("*") if p.is_file() and p.name != "README.md")


def test_recorded_kiro_files_hold_no_private_data() -> None:
    """Addresses, keys, paths, hosts, tool and session ids, and the system prompt are all made up or removed."""
    found = []
    for path in recorded_files():
        text = path.read_text(encoding="utf-8")
        found += [f"{path.name}: {m.group(0)[:30]}" for m in PRIVATE.finditer(text)]
        found += [f"{path.name}: real id {m.group(0)[:13]}" for m in UUID.finditer(text) if not m.group(0).startswith(MADE_UP_ID)]
    assert not found, found[:10]


def test_every_recorded_line_is_json_and_every_session_has_its_own_log() -> None:
    """Each session folder holds session.json and messages.jsonl, and every line parses. Subagent logs sit in sub-executions."""
    for path in recorded_files():
        if path.suffix == ".jsonl":
            for line in path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    json.loads(line)
    sessions = [p for p in RECORDED.rglob("sess_*") if p.is_dir()]
    assert sessions, "no recorded sessions"
    for folder in sessions:
        assert (folder / "session.json").is_file(), folder
        assert (folder / "messages.jsonl").is_file(), folder
        assert SESSION_DIR.fullmatch(folder.name) or folder.name.startswith(f"sess_{MADE_UP_ID}"), folder
        assert folder.parent.name == MADE_UP_WORKSPACE, folder


def test_every_reasoning_signature_is_removed() -> None:
    """A thinking signature is opaque but shaped like a token, so every recorded one is replaced by [removed]."""
    for path in recorded_files():
        if path.suffix == ".jsonl":
            for line in path.read_text(encoding="utf-8").splitlines():
                record = json.loads(line) if line.strip() else {}
                payload = record.get("payload", record)
                if "reasoningSignature" in payload:
                    assert payload["reasoningSignature"] == "[removed]", path.name


def test_a_real_looking_id_or_path_is_caught_and_a_made_up_one_is_not() -> None:
    """A tool call id names the recording machine's session, so only the made-up form is allowed. Made-up paths are allowed too."""
    assert PRIVATE.search("call_" + "Xq7" * 8)
    assert PRIVATE.search("run_command_call_" + "Xq7" * 8)
    assert PRIVATE.search("/Users/" + "pat" + "/work")
    assert PRIVATE.search("/home/" + "pat" + "/work")
    assert PRIVATE.search("/tmp/" + "scratch")
    assert PRIVATE.search("https://example.com/x")
    assert not PRIVATE.search("call_" + "0" * 20 + "1")
    assert not PRIVATE.search("run_command_call_" + "0" * 20 + "1")
    assert not PRIVATE.search("/home/ana/.kiro")
    assert not PRIVATE.search("/work/ana/demo/acme-shop")
    assert not PRIVATE.search("tool_call_approval")


def test_a_made_up_key_is_caught_but_a_word_ending_in_sk_is_not() -> None:
    """The key pattern must not match inside words such as task-notification, or it damages good text."""
    made_up_key = "sk-" + "x" * 12
    assert PRIVATE.search(f"key {made_up_key} here")
    assert not PRIVATE.search("<task-notification>")
    assert not PRIVATE.search("the task-notification tag closes")
