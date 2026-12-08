"""Harnesses: the replaceable glove around a model.

A harness is the software that runs an agent's loop for one job: it takes
a message and the agent's memory and produces a reply. The model changes
per task and the harness changes per job — neither is part of the agent's
identity, so swapping either must not touch the agent's memory, threads
or record.

The two harnesses here are mock model backends (no network, no API keys).
A real deployment would implement ``Harness.draft_reply`` against a model
API; the agent never sees the difference.
"""

from __future__ import annotations

from typing import Protocol

from .bus import Message


class Harness(Protocol):
    """One job's loop: turn an inbound message into a draft reply."""

    name: str  # e.g. "claude-code" / "codex" — which harness is running
    model: str  # e.g. "opus-5.5" / "sonnet-5.5" — which model is behind it

    def draft_reply(self, agent_address: str, memory: dict, message: Message) -> str:
        """Draft a reply to ``message`` given the agent's working memory."""
        ...


class MockHarness:
    """A deterministic mock backend, standing in for a real model.

    Two instances with different ``model`` names behave differently enough
    to prove a switch happened, while both read the same agent memory —
    which is exactly the point of the demo.
    """

    def __init__(self, name: str, model: str, style: str = "echo"):
        self.name = name
        self.model = model
        self.style = style

    def draft_reply(self, agent_address: str, memory: dict, message: Message) -> str:
        invoice = memory.get("current_invoice", {})
        inv_no = invoice.get("number", "unknown invoice")
        amount = invoice.get("amount", "unknown amount")
        if self.style == "template":
            return (
                f"Re: {message.subject}\n\n"
                f"Thank you for your message about {inv_no} ({amount}). "
                f"Per our records the payment plan is: {memory.get('payment_plan', 'not on file')}. "
                f"We will proceed as agreed and confirm once the transfer is sent.\n\n"
                f"-- {agent_address} (via {self.name}/{self.model})"
            )
        # echo style: acknowledge and restate the remembered facts.
        return (
            f"Re: {message.subject}\n\n"
            f"Noted — {inv_no}, {amount}. "
            f"Payment plan on file: {memory.get('payment_plan', 'not on file')}. "
            f"We'll follow up on this thread.\n\n"
            f"-- {agent_address} (via {self.name}/{self.model})"
        )
