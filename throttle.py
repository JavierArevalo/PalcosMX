"""
throttle.py
Rate limits stored in the database. Serverless instances share no memory, so
an in-memory limiter would give every instance its own count.

Counters use their own short transaction. The request's transaction rolls back
on any 4xx response, which would otherwise erase every failed attempt.
"""
from __future__ import annotations

import hashlib
import hmac
import random
import time
from dataclasses import dataclass

from flask import current_app
from sqlalchemy import case, delete, select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from db import engine
from models import AuthThrottle

MINUTE = 60
HOUR = 60 * MINUTE

_table = AuthThrottle.__table__


@dataclass(frozen=True)
class Rule:
    name: str
    limit: int
    window: int  # seconds


def _key(rule: Rule, identity: str) -> str:
    message = f"{rule.name}:{identity}".encode()
    return hmac.new(current_app.secret_key.encode(), message, hashlib.sha256).hexdigest()


def retry_after(rule: Rule, identity: str) -> int:
    """Seconds until this identity may try again, or 0 if it isn't blocked."""
    now = time.time()
    with engine.begin() as connection:
        row = connection.execute(
            select(_table.c.count, _table.c.reset_at).where(_table.c.key == _key(rule, identity))
        ).first()
    if row is None or row.reset_at <= now or row.count < rule.limit:
        return 0
    return max(1, int(row.reset_at - now))


def record(rule: Rule, identity: str) -> None:
    """Count one attempt, atomically, starting a new window if the last ended."""
    now = time.time()
    insert = postgres_insert if engine.dialect.name == "postgresql" else sqlite_insert
    expired = _table.c.reset_at <= now
    statement = insert(_table).values(
        key=_key(rule, identity), count=1, reset_at=now + rule.window)
    statement = statement.on_conflict_do_update(
        index_elements=[_table.c.key],
        set_={
            "count": case((expired, 1), else_=_table.c.count + 1),
            "reset_at": case((expired, now + rule.window), else_=_table.c.reset_at),
        },
    )
    with engine.begin() as connection:
        connection.execute(statement)
        if random.random() < 0.01:  # keep the table from growing forever
            connection.execute(delete(_table).where(_table.c.reset_at <= now))


def clear(rule: Rule, identity: str) -> None:
    with engine.begin() as connection:
        connection.execute(delete(_table).where(_table.c.key == _key(rule, identity)))
