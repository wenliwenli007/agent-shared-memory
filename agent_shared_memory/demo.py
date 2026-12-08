"""Demo: the scheme, proven end to end.

Two agents — an accounts-payable clerk and a supplier — exchange messages
over a simulated multi-day thread. Midway, the clerk's model/harness is
switched (the way you would move a job from Claude Code to Codex, or swap
Opus for a cheaper model). The demo then verifies the newsletter's claim:

- the clerk's identity never changed,
- its memory survived the switch,
- the thread stayed one continuous, verifiable chain,
- the append-only record is complete and in order.

Run:  python -m agent_shared_memory.cli demo
       (or: python demo.py)
"""

from __future__ import annotations

from .agent import Agent
from .bus import MessageBus
from .harness import MockHarness
from .identity import AgentIdentity
from .store import Store


def check(name: str, ok: bool, detail: str = "") -> bool:
    mark = "PASS" if ok else "FAIL"
    print(f"  [{mark}] {name}" + (f" — {detail}" if detail else ""))
    return ok


def run_demo() -> bool:
    print("agent-shared-memory demo")
    print("=" * 60)
    store = Store(":memory:")
    bus = MessageBus(store)

    # Day 1 — the clerk starts on harness 1 (model A).
    clerk = Agent(
        AgentIdentity(
            "ap-clerk@agents.local", owner="alice", permissions={"draft", "send"}
        ),
        store,
        bus,
        MockHarness("claude-code", "opus-5.5", style="echo"),
    )
    supplier = Agent(
        AgentIdentity(
            "supplier@vendor.local", owner="vendor-ops", permissions={"draft", "send"}
        ),
        store,
        bus,
        MockHarness("vendor-portal", "sonnet-5.5", style="template"),
    )
    print(f"Day 1: clerk runs on {clerk.harness.name}/{clerk.harness.model}")

    # The clerk learns the invoice facts and records them in shared memory.
    clerk.remember(
        "current_invoice", {"number": "INV-1042", "amount": "$4,850.00"}
    )
    clerk.remember("payment_plan", "net-30, 2% discount if paid by Dec 15")
    m1 = clerk.send(
        "supplier@vendor.local",
        "Invoice INV-1042 — payment plan",
        "Hi, confirming invoice INV-1042 ($4,850.00). We are on net-30 with "
        "a 2% discount if paid by Dec 15. Please confirm the bank details "
        "on file are still correct.",
    )
    print(f"  clerk -> supplier: {m1.subject} (thread {m1.thread_id[:13]}...)")

    # Day 2 — the supplier replies on the same thread.
    print("Day 2: supplier replies on the thread")
    inbox = supplier.inbox()
    assert len(inbox) == 1 and inbox[0].message_id == m1.message_id
    m2 = supplier.reply(inbox[0])
    print(f"  supplier -> clerk: {m2.subject}")

    # Midway: the clerk's harness/model is switched. Nothing else changes.
    print("Day 2 (later): switching the clerk's harness/model mid-thread")
    print(f"  before: {clerk.harness.name}/{clerk.harness.model}")
    clerk.attach_harness(MockHarness("codex", "gpt-5.2", style="template"))
    print(f"  after:  {clerk.harness.name}/{clerk.harness.model}")

    # Day 3 — the clerk keeps working the same thread, with the new model,
    # drafting from the same memory the old harness recorded.
    print("Day 3: clerk continues the thread with the new harness")
    m3 = clerk.reply(clerk.inbox()[0])
    print(f"  clerk -> supplier: {m3.subject}")

    # -- verification ------------------------------------------------------
    print("\nVerification (the newsletter's claims, checked):")
    results = []

    results.append(
        check(
            "identity unchanged across harness switch",
            clerk.address == "ap-clerk@agents.local"
            and clerk.identity.owner == "alice"
            and clerk.identity.permissions == {"draft", "send"},
            f"address={clerk.address}",
        )
    )

    results.append(
        check(
            "memory survived the switch",
            clerk.recall("current_invoice")
            == {"number": "INV-1042", "amount": "$4,850.00"}
            and clerk.recall("payment_plan")
            == "net-30, 2% discount if paid by Dec 15",
        )
    )

    thread = clerk.read_thread(m1.thread_id)
    results.append(
        check(
            "thread is one continuous chain (3 messages, same thread_id)",
            len(thread) == 3 and all(m.thread_id == m1.thread_id for m in thread),
            f"{len(thread)} messages",
        )
    )
    results.append(
        check(
            "References chain is intact (email semantics)",
            thread[1].in_reply_to == m1.message_id
            and thread[1].references == (m1.message_id,)
            and thread[2].in_reply_to == m2.message_id
            and thread[2].references == (m1.message_id, m2.message_id),
        )
    )

    events = clerk.record()
    types = [e["type"] for e in events]
    results.append(
        check(
            "append-only record is complete and in order",
            types
            == [
                "agent_created",
                "harness_attached",
                "memory_set",
                "memory_set",
                "message_sent",
                "harness_switched",
                "message_sent",
            ]
            and [e["seq"] for e in events] == list(range(1, len(events) + 1)),
            f"{len(events)} events: {', '.join(types)}",
        )
    )

    # The record lives outside the clerk's own transcript: the supplier's
    # inbox holds the clerk's messages too.
    results.append(
        check(
            "record also exists outside the clerk (supplier inbox)",
            len(supplier.inbox()) == 2
            and all(m.from_addr == "ap-clerk@agents.local" for m in supplier.inbox()),
            "2 messages from clerk in supplier inbox",
        )
    )

    # The reply drafted after the switch still used the old memory.
    results.append(
        check(
            "post-switch reply used pre-switch memory",
            "INV-1042" in m3.body and "$4,850.00" in m3.body,
        )
    )

    print()
    passed = sum(results)
    print(f"{passed}/{len(results)} checks passed")
    store.close()
    return passed == len(results)


if __name__ == "__main__":
    raise SystemExit(0 if run_demo() else 1)
