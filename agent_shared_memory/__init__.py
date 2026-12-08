"""agent-shared-memory: identity outlives the harness.

A minimal reference implementation of the scheme in the AgentMail
newsletter "Single-player harnesses are doomed to fail" (AgentNews #38):
separate the agent's identity from its harness, keep the record in an
append-only log, and let agents communicate with email semantics so the
record lives outside any single transcript.
"""

from .agent import Agent, PermissionDenied
from .bus import LocalTransport, MailTransport, Message, MessageBus, new_message_id
from .harness import Harness, MockHarness
from .identity import AgentIdentity
from .store import Store

__all__ = [
    "Agent",
    "AgentIdentity",
    "Harness",
    "LocalTransport",
    "MailTransport",
    "Message",
    "MessageBus",
    "MockHarness",
    "PermissionDenied",
    "Store",
    "new_message_id",
]

__version__ = "0.1.0"
