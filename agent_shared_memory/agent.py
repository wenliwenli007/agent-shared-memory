"""Agent: an identity + shared memory + a message bus, driven by a harness.

The agent owns nothing but its identity. Memory, threads and the
append-only record live in the shared store, so the agent survives any
harness or model switch: ``attach_harness()`` swaps the glove, the hand
stays the same.

Permissions are enforced here, at the edge: an identity without the
``send`` capability cannot send, and one without ``draft`` cannot draft.
An agent can ignore an instruction in its context window; it cannot use
a permission it was never given.
"""

from __future__ import annotations

from .bus import Message, MessageBus
from .harness import Harness
from .identity import AgentIdentity
from .store import Store


class PermissionDenied(PermissionError):
    pass


class Agent:
    def __init__(
        self,
        identity: AgentIdentity,
        store: Store,
        bus: MessageBus,
        harness: Harness,
    ):
        self.identity = identity
        self.store = store
        self.bus = bus
        self.harness = harness
        self.store.register_agent(identity)
        self.store.append_event(
            identity.address,
            "harness_attached",
            {"harness": harness.name, "model": harness.model},
        )

    # -- identity ---------------------------------------------------------

    @property
    def address(self) -> str:
        return self.identity.address

    def attach_harness(self, harness: Harness) -> None:
        """Swap the harness/model backend. Identity, memory, threads and
        the event record are untouched — that is the whole point."""
        old = {"harness": self.harness.name, "model": self.harness.model}
        self.harness = harness
        self.store.append_event(
            self.address,
            "harness_switched",
            {
                "from": old,
                "to": {"harness": harness.name, "model": harness.model},
            },
        )

    # -- memory -----------------------------------------------------------

    def remember(self, key: str, value) -> None:
        self.store.remember(self.address, key, value)

    def recall(self, key: str, default=None):
        return self.store.recall(self.address, key, default)

    def memory(self) -> dict:
        return self.store.memory_all(self.address)

    def record(self) -> list[dict]:
        """The append-only record of what this agent has done."""
        return self.store.events(self.address)

    # -- messaging ----------------------------------------------------------

    def send(
        self,
        to_addr: str,
        subject: str,
        body: str,
        in_reply_to: str | None = None,
    ) -> Message:
        if not self.identity.can("send"):
            raise PermissionDenied(
                f"{self.address} has no 'send' permission; "
                "an agent cannot use a permission it was never given"
            )
        message = self.bus.send(
            self.address, to_addr, subject, body, in_reply_to=in_reply_to
        )
        self.store.append_event(
            self.address,
            "message_sent",
            {
                "message_id": message.message_id,
                "thread_id": message.thread_id,
                "to": to_addr,
                "subject": subject,
            },
        )
        return message

    def draft_reply(self, message: Message) -> str:
        if not self.identity.can("draft"):
            raise PermissionDenied(f"{self.address} has no 'draft' permission")
        return self.harness.draft_reply(self.address, self.memory(), message)

    def reply(self, message: Message, body: str | None = None) -> Message:
        """Reply on the same thread. If ``body`` is omitted, the harness
        drafts the reply from the agent's memory."""
        if body is None:
            body = self.draft_reply(message)
        subject = message.subject
        if not subject.lower().startswith("re:"):
            subject = f"Re: {subject}"
        return self.send(
            message.from_addr, subject, body, in_reply_to=message.message_id
        )

    def inbox(self, limit: int = 100) -> list[Message]:
        return self.bus.inbox(self.address, limit=limit)

    def read_thread(self, thread_id: str) -> list[Message]:
        return self.bus.thread(thread_id)
