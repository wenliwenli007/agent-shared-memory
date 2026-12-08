"""Shared memory store (SQLite).

One SQLite file holds everything an agent needs to survive a harness or
model switch:

- ``agents``: the registered identities (address, owner, permissions).
- ``events``: an append-only log — the agent's durable record of what it
  has done. Rows are only ever inserted, never updated or deleted.
- ``memory``: the agent's working memory (key/value facts), upsertable.
- ``messages``: the email-style message store (see ``bus.py``).

The store is the "shared memory" in the project's name: any harness that
opens the same file sees the same identity, the same memory and the same
record. Nothing about the agent lives inside a harness process.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

from .identity import AgentIdentity

_SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    address     TEXT PRIMARY KEY,
    owner       TEXT NOT NULL,
    permissions TEXT NOT NULL,  -- JSON list of capability strings
    created_at  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    agent_address TEXT NOT NULL,
    seq           INTEGER NOT NULL,
    type          TEXT NOT NULL,
    payload       TEXT NOT NULL,  -- JSON object
    created_at    REAL NOT NULL,
    UNIQUE (agent_address, seq)
);

CREATE TABLE IF NOT EXISTS memory (
    agent_address TEXT NOT NULL,
    key           TEXT NOT NULL,
    value         TEXT NOT NULL,  -- JSON value
    updated_at    REAL NOT NULL,
    PRIMARY KEY (agent_address, key)
);

CREATE TABLE IF NOT EXISTS messages (
    message_id  TEXT PRIMARY KEY,
    thread_id   TEXT NOT NULL,
    from_addr   TEXT NOT NULL,
    to_addr     TEXT NOT NULL,
    in_reply_to TEXT,
    "references" TEXT NOT NULL,  -- JSON list of ancestor Message-IDs
    subject     TEXT NOT NULL,
    body        TEXT NOT NULL,
    created_at  REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_thread ON messages (thread_id, created_at);
CREATE INDEX IF NOT EXISTS idx_messages_to ON messages (to_addr, created_at);
CREATE INDEX IF NOT EXISTS idx_events_agent ON events (agent_address, seq);
"""


class Store:
    """Thread-safe SQLite backing store for identities, memory and events."""

    def __init__(self, path: str | Path = ":memory:"):
        self.path = str(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.executescript(_SCHEMA)
            self._conn.commit()

    # -- identities ------------------------------------------------------

    def register_agent(self, identity: AgentIdentity) -> AgentIdentity:
        """Register an identity. Re-registering the same address with the
        same owner/permissions is a no-op; any change is rejected — an
        identity never silently changes."""
        with self._lock:
            row = self._conn.execute(
                "SELECT owner, permissions FROM agents WHERE address = ?",
                (identity.address,),
            ).fetchone()
            if row is not None:
                existing = AgentIdentity(
                    address=identity.address,
                    owner=row["owner"],
                    permissions=set(json.loads(row["permissions"])),
                )
                if existing != identity:
                    raise ValueError(
                        f"identity for {identity.address} already exists with "
                        f"different owner/permissions; identities never change"
                    )
                return existing
            self._conn.execute(
                "INSERT INTO agents (address, owner, permissions, created_at)"
                " VALUES (?, ?, ?, ?)",
                (
                    identity.address,
                    identity.owner,
                    json.dumps(sorted(identity.permissions)),
                    time.time(),
                ),
            )
            self._conn.commit()
            self.append_event(identity.address, "agent_created", identity.to_dict())
            return identity

    def get_agent(self, address: str) -> AgentIdentity | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT owner, permissions FROM agents WHERE address = ?",
                (address,),
            ).fetchone()
        if row is None:
            return None
        return AgentIdentity(
            address=address,
            owner=row["owner"],
            permissions=set(json.loads(row["permissions"])),
        )

    def list_agents(self) -> list[AgentIdentity]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT address, owner, permissions FROM agents ORDER BY address"
            ).fetchall()
        return [
            AgentIdentity(
                address=r["address"],
                owner=r["owner"],
                permissions=set(json.loads(r["permissions"])),
            )
            for r in rows
        ]

    # -- append-only event log --------------------------------------------

    def append_event(self, agent_address: str, event_type: str, payload: dict) -> int:
        """Append one event to the agent's record. Returns the sequence
        number. There is no update or delete API on purpose."""
        with self._lock:
            row = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) AS m FROM events WHERE agent_address = ?",
                (agent_address,),
            ).fetchone()
            seq = row["m"] + 1
            self._conn.execute(
                "INSERT INTO events (agent_address, seq, type, payload, created_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (agent_address, seq, event_type, json.dumps(payload), time.time()),
            )
            self._conn.commit()
            return seq

    def events(self, agent_address: str) -> list[dict]:
        """The agent's full record, in append order."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT seq, type, payload, created_at FROM events"
                " WHERE agent_address = ? ORDER BY seq",
                (agent_address,),
            ).fetchall()
        return [
            {
                "seq": r["seq"],
                "type": r["type"],
                "payload": json.loads(r["payload"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    # -- working memory ----------------------------------------------------

    def remember(self, agent_address: str, key: str, value) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO memory (agent_address, key, value, updated_at)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT (agent_address, key) DO UPDATE"
                " SET value = excluded.value, updated_at = excluded.updated_at",
                (agent_address, key, json.dumps(value), time.time()),
            )
            self._conn.commit()
            self.append_event(
                agent_address, "memory_set", {"key": key, "value": value}
            )

    def recall(self, agent_address: str, key: str, default=None):
        with self._lock:
            row = self._conn.execute(
                "SELECT value FROM memory WHERE agent_address = ? AND key = ?",
                (agent_address, key),
            ).fetchone()
        return json.loads(row["value"]) if row is not None else default

    def memory_all(self, agent_address: str) -> dict:
        with self._lock:
            rows = self._conn.execute(
                "SELECT key, value FROM memory WHERE agent_address = ? ORDER BY key",
                (agent_address,),
            ).fetchall()
        return {r["key"]: json.loads(r["value"]) for r in rows}

    def close(self) -> None:
        with self._lock:
            self._conn.close()
