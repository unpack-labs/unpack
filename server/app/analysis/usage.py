"""What sessions, findings, repeated problems and machines took, as it is stored and added up. Each unit on its own.

The format is in unpack_core/usage.py.
"""

from __future__ import annotations

from typing import Any

from unpack_core.harnesses import main_unit
from unpack_core.schema import Cost, SessionSummary
from unpack_core.usage import CREDITS, TOKENS, Amount, Basis, Usage, usage_of_cost, usage_of_credits

from ..config import settings

_SPLIT = ("input", "output", "cached")


def read(value: dict[str, Any] | None) -> Usage:
    return Usage.model_validate(value) if value else Usage()


def stored(usage: Usage) -> dict[str, Any]:
    """As it is written to the database."""
    return usage.model_dump()


def credits(value: dict[str, Any] | None) -> float | None:
    """The credits among what was stored, for the answers that name them. None: unknown, or counted in another unit."""
    amount = read(value).of(CREDITS)
    return None if amount is None or amount.amount is None else float(amount.amount)


def _unknown(agent: str) -> Usage:
    return Usage(amounts=(Amount(unit=main_unit(agent)),))


def of_session(summary: SessionSummary, agent: str) -> Usage:
    if summary.usage is not None:
        return summary.usage
    return usage_of_credits(summary.credits) if summary.credits is not None else _unknown(agent)  # older CLIs send credits


def of_finding(cost: Cost, agent: str) -> Usage:
    if cost.usage is None and cost.credits is None and cost.tokens is None:
        return _unknown(agent)
    return usage_of_cost(cost)


def combined_basis(bases: set[Basis]) -> Basis:
    """A sum is only as certain as its least certain part."""
    return next((b for b in ("unknown", "estimate", "at_most") if b in bases), "exact")


def total(unit: str, amounts: list[Amount], decimals: int) -> Amount:
    """The sum of the known figures of one unit. Who shows it also says how many figures are unknown."""
    known = [a for a in amounts if a.amount is not None]
    if not known:
        return Amount(unit=unit)
    split = {n: sum(getattr(a, n) for a in known) for n in _SPLIT if all(getattr(a, n) is not None for a in known)}
    return Amount(unit=unit, amount=round(sum(a.amount for a in known), decimals), basis=combined_basis({a.basis for a in known}), **split)


def units(usages: list[Usage]) -> list[str]:
    return sorted({a.unit for u in usages for a in u.amounts})


def costly_from(unit: str) -> float | None:
    """From how much of a unit on a problem counts as costly. None: in this unit, cost never does."""
    return {CREDITS: settings.ISSUE_COSTLY_CREDITS, TOKENS: settings.ISSUE_COSTLY_TOKENS}.get(unit)
