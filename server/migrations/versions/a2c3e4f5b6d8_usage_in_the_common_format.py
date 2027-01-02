"""Usage of sessions, findings, repeated problems and machines, in the format of unpack_core/usage.py.

Until now all of it was a number of credits. The downgrade keeps the credits; what was counted in another unit has no place in the older tables.

Revision ID: a2c3e4f5b6d8
Revises: a1b2c3d4e5f7
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from cryptography.fernet import InvalidToken
from sqlalchemy.dialects import postgresql

from server.app.security import Private

revision: str = "a2c3e4f5b6d8"
down_revision: str | None = "a1b2c3d4e5f7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOTHING = sa.text("""'{"amounts": []}'""")
BATCH = 500


def _usage(figure: str, basis: str, unit: str = "credits") -> str:
    """SQL for one stored amount. A missing figure stays unknown."""
    return (f"jsonb_build_object('amounts', jsonb_build_array(jsonb_build_object('unit', '{unit}', 'amount', {figure}, "
            f"'basis', CASE WHEN ({figure}) IS NULL THEN 'unknown' ELSE {basis} END, 'input', NULL, 'output', NULL, 'cached', NULL)))")


def _credits(column: str) -> str:
    """SQL for the credits in a stored usage."""
    return f"(SELECT (a->>'amount')::float8 FROM jsonb_array_elements({column}->'amounts') a WHERE a->>'unit' = 'credits')"


def _findings() -> None:
    """What a finding's figure means is only in its encrypted body, as are its tokens."""
    bind = op.get_bind()
    table = sa.table("findings", sa.column("id", sa.BigInteger), sa.column("credits", sa.Float), sa.column("usage", postgresql.JSONB))
    old_basis = {"upper_limit": "at_most", "after_first_failure": "exact"}
    last = 0
    while rows := bind.execute(sa.select(table.c.id, table.c.credits).where(table.c.id > last).order_by(table.c.id).limit(BATCH)).all():
        for row in rows:
            try:
                body = bind.execute(sa.text("SELECT body FROM findings WHERE id = :i").columns(body=Private), {"i": row.id}).scalar_one()
                cost = body.get("cost") or {}
            except InvalidToken:  # written with a key that is gone: the figure is kept, what it means is not known
                cost = {}
            basis = old_basis.get(cost.get("basis"), "unknown")
            amounts = [{"unit": unit, "amount": n, "basis": basis, "input": None, "output": None, "cached": None}
                       for unit, n in (("credits", row.credits), ("tokens", cost.get("tokens"))) if n is not None]
            nothing = {"unit": "credits", "amount": None, "basis": "unknown", "input": None, "output": None, "cached": None}
            bind.execute(table.update().where(table.c.id == row.id).values(usage={"amounts": amounts or [nothing]}))
        last = rows[-1].id


def upgrade() -> None:
    for table in ("sessions", "findings"):
        op.add_column(table, sa.Column("usage", postgresql.JSONB(), nullable=False, server_default=NOTHING))
    for table in ("issues", "devices"):
        op.add_column(table, sa.Column("usage", postgresql.JSONB(), nullable=True))
    op.execute(f"UPDATE sessions SET usage = {_usage('credits', chr(39) + 'exact' + chr(39))}")
    _findings()
    # The sum of a repeated problem did not keep what it means. The next grouping works it out.
    op.execute(f"UPDATE issues SET usage = {_usage('credits', chr(39) + 'unknown' + chr(39))} WHERE credits IS NOT NULL")
    one = _usage("(value #>> '{}')::float8", "'exact'")
    op.execute(f"UPDATE devices SET usage = coalesce((SELECT jsonb_object_agg(key, {one}) FROM jsonb_each(credits)), '{{}}'::jsonb) "
               "WHERE jsonb_typeof(credits) = 'object'")
    for table in ("sessions", "findings", "issues", "devices"):
        op.drop_column(table, "credits")


def downgrade() -> None:
    for table in ("sessions", "findings", "issues"):
        op.add_column(table, sa.Column("credits", sa.Float(), nullable=True))
        op.execute(f"UPDATE {table} SET credits = {_credits('usage')}")
    op.add_column("devices", sa.Column("credits", postgresql.JSONB(), nullable=True))
    day = _credits("value")
    op.execute(f"UPDATE devices SET credits = coalesce((SELECT jsonb_object_agg(key, {day}) FROM jsonb_each(usage) "
               f"WHERE {day} IS NOT NULL), '{{}}'::jsonb) WHERE usage IS NOT NULL")
    for table in ("sessions", "findings", "issues", "devices"):
        op.drop_column(table, "usage")
