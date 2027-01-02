"""How each harness is shown: its name, unit, limits and words. The server sends these to the website.

Adding a harness means adding its description here. usage.md shows the format.
"""

from __future__ import annotations

from .usage import CREDITS, TOKENS, HarnessDescription, Unit, Words

KIRO = HarnessDescription(
    id="kiro", name="Kiro", unit=Unit(id=CREDITS, one="credit", many="credits", decimals=2), limits=("amount_per_day",),
    words=Words(rule_file="steering file", rule_files="steering files"),
)
CLAUDE_CODE = HarnessDescription(
    id="claude-code", name="Claude Code", unit=Unit(id=TOKENS, one="token", many="tokens", decimals=0),
    limits=("amount_per_day", "pause_at_percent"), words=Words(rule_file="CLAUDE.md", rule_files="CLAUDE.md files"),
)
HARNESSES: dict[str, HarnessDescription] = {h.id: h for h in (KIRO, CLAUDE_CODE)}


def main_unit(agent: str) -> str:
    """The unit that a session's harness counts in. Only CLIs that count credits send sessions of a harness that isn't described."""
    described = HARNESSES.get(agent)
    return described.unit.id if described else CREDITS
