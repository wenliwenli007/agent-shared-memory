"""Agent identity: the part that never changes.

An agent's identity is its stable address (an email address), the human
owner it acts for, and the permissions it was granted. The model changes
per task and the harness changes per job; the identity never changes.

This mirrors the AgentMail newsletter's scheme ("Single-player harnesses
are doomed to fail", AgentNews #38): the identity is the agent's address,
its owner, what it is allowed to do, and its record of what it has done.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field


@dataclass(frozen=True)
class AgentIdentity:
    """A stable, portable agent identity.

    Frozen: once created, an identity cannot be edited in place. If the
    owner or the permission set must change, that is itself a new identity
    (a new address), never a silent edit of the old one.
    """

    address: str  # the agent's email address, e.g. "ap-clerk@agents.local"
    owner: str  # the human the agent acts for, e.g. "alice"
    permissions: frozenset = field(default_factory=frozenset)  # e.g. {"draft", "send"}

    def __post_init__(self) -> None:
        if "@" not in self.address or not self.address.strip():
            raise ValueError(f"not a valid agent address: {self.address!r}")
        if not self.owner.strip():
            raise ValueError("owner must not be empty")
        # Normalise permissions to a frozenset of lowercase strings.
        object.__setattr__(
            self, "permissions", frozenset(p.strip().lower() for p in self.permissions)
        )

    def can(self, permission: str) -> bool:
        """Whether this identity holds a capability (e.g. "send", "draft")."""
        return permission.strip().lower() in self.permissions

    def to_dict(self) -> dict:
        return {
            "address": self.address,
            "owner": self.owner,
            "permissions": sorted(self.permissions),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AgentIdentity":
        return cls(
            address=data["address"],
            owner=data["owner"],
            permissions=set(data.get("permissions", [])),
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)
