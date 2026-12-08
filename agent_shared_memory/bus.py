"""Email-style message bus.

Agents talk to each other the way email works, because email is the one
addressing system every other system already speaks:

- Every message carries a ``Message-ID``.
- Replies chain through ``In-Reply-To`` and ``References`` headers, so a
  thread is a verifiable chain, not a single process's transcript.
- The record of what an agent said lives outside the agent: in the
  recipient's inbox (here, the shared store) and, with a real transport,
  on a mail server.

Delivery here is local (the shared SQLite store) so the demo runs with no
network and no keys. A real SMTP/IMAP transport can be plugged in later
through the ``MailTransport`` interface — the bus only calls
``transport.deliver(message)`` and never assumes how delivery happens.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Protocol

from .store import Store


def new_message_id(domain: str = "agents.local") -> str:
    """A globally unique Message-ID, in RFC 5322 angle-bracket form."""
    return f"<{uuid.uuid4().hex}@{domain}>"


@dataclass(frozen=True)
class Message:
    message_id: str
    thread_id: str
    from_addr: str
    to_addr: str
    subject: str
    body: str
    in_reply_to: str | None = None
    references: tuple = field(default_factory=tuple)
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {
            "message_id": self.message_id,
            "thread_id": self.thread_id,
            "from": self.from_addr,
            "to": self.to_addr,
            "in_reply_to": self.in_reply_to,
            "references": list(self.references),
            "subject": self.subject,
            "body": self.body,
            "created_at": self.created_at,
        }


class MailTransport(Protocol):
    """How a message physically reaches the recipient's inbox.

    The bus stores the message locally first (the record), then hands it to
    the transport. ``LocalTransport`` delivers into the same store; a real
    deployment would implement this over SMTP for sending and IMAP/webhook
    for receiving.
    """

    def deliver(self, message: Message) -> None: ...


class LocalTransport:
    """Loopback transport: delivery is a no-op because the message is
    already in the shared store, which *is* the recipient's inbox."""

    def deliver(self, message: Message) -> None:
        return None


class MessageBus:
    """Threaded, email-semantics messaging over a shared store."""

    def __init__(self, store: Store, transport: MailTransport | None = None):
        self.store = store
        self.transport = transport or LocalTransport()

    def send(
        self,
        from_addr: str,
        to_addr: str,
        subject: str,
        body: str,
        in_reply_to: str | None = None,
    ) -> Message:
        """Send a message. Threading follows RFC 5322:

        - No ``in_reply_to``: the message starts a new thread; its
          ``thread_id`` is its own Message-ID and ``references`` is empty.
        - With ``in_reply_to``: the message joins the parent's thread and
          its ``references`` extend the parent's chain by the parent's ID.
        """
        if not from_addr or not to_addr:
            raise ValueError("from_addr and to_addr are required")
        if in_reply_to is not None:
            parent = self.get(in_reply_to)
            if parent is None:
                raise ValueError(f"no such parent message: {in_reply_to}")
            thread_id = parent.thread_id
            references = tuple(parent.references) + (parent.message_id,)
        else:
            thread_id = None  # set to our own id below
            references = ()
        message_id = new_message_id()
        if thread_id is None:
            thread_id = message_id
        message = Message(
            message_id=message_id,
            thread_id=thread_id,
            from_addr=from_addr,
            to_addr=to_addr,
            subject=subject,
            body=body,
            in_reply_to=in_reply_to,
            references=references,
        )
        with self.store._lock:
            self.store._conn.execute(
                "INSERT INTO messages"
                " (message_id, thread_id, from_addr, to_addr, in_reply_to,"
                '  "references", subject, body, created_at)'
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    message.message_id,
                    message.thread_id,
                    message.from_addr,
                    message.to_addr,
                    message.in_reply_to,
                    json.dumps(list(message.references)),
                    message.subject,
                    message.body,
                    message.created_at,
                ),
            )
            self.store._conn.commit()
        self.transport.deliver(message)
        return message

    def get(self, message_id: str) -> Message | None:
        with self.store._lock:
            row = self.store._conn.execute(
                "SELECT * FROM messages WHERE message_id = ?", (message_id,)
            ).fetchone()
        return self._row_to_message(row) if row is not None else None

    def inbox(self, address: str, limit: int = 100) -> list[Message]:
        """Messages addressed to ``address``, newest first."""
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT * FROM messages WHERE to_addr = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (address, limit),
            ).fetchall()
        return [self._row_to_message(r) for r in rows]

    def outbox(self, address: str, limit: int = 100) -> list[Message]:
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT * FROM messages WHERE from_addr = ?"
                " ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (address, limit),
            ).fetchall()
        return [self._row_to_message(r) for r in rows]

    def thread(self, thread_id: str) -> list[Message]:
        """Every message in a thread, oldest first — the full conversation."""
        with self.store._lock:
            rows = self.store._conn.execute(
                "SELECT * FROM messages WHERE thread_id = ?"
                " ORDER BY created_at ASC, rowid ASC",
                (thread_id,),
            ).fetchall()
        return [self._row_to_message(r) for r in rows]

    @staticmethod
    def _row_to_message(row) -> Message:
        return Message(
            message_id=row["message_id"],
            thread_id=row["thread_id"],
            from_addr=row["from_addr"],
            to_addr=row["to_addr"],
            subject=row["subject"],
            body=row["body"],
            in_reply_to=row["in_reply_to"],
            references=tuple(json.loads(row["references"])),
            created_at=row["created_at"],
        )
