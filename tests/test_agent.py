"""Agent end to end: send/receive, permissions, harness switch.

The core claim under test: swapping the harness (or the model behind it)
does not touch the agent's identity, memory, threads or record.
"""

import unittest

from agent_shared_memory.agent import Agent, PermissionDenied
from agent_shared_memory.bus import MessageBus
from agent_shared_memory.harness import MockHarness
from agent_shared_memory.identity import AgentIdentity
from agent_shared_memory.store import Store


def make_agent(store, bus, address, owner="alice", permissions=("draft", "send"),
                harness=None):
    return Agent(
        AgentIdentity(address, owner, set(permissions)),
        store,
        bus,
        harness or MockHarness("harness-1", "model-a", style="echo"),
    )


class TestAgent(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.bus = MessageBus(self.store)
        self.clerk = make_agent(self.store, self.bus, "ap-clerk@agents.local")
        self.supplier = make_agent(
            self.store, self.bus, "supplier@vendor.local", owner="vendor-ops"
        )

    def tearDown(self):
        self.store.close()

    def test_send_and_receive_round_trip(self):
        sent = self.clerk.send(
            "supplier@vendor.local", "Invoice", "Please confirm INV-1."
        )
        inbox = self.supplier.inbox()
        self.assertEqual(len(inbox), 1)
        self.assertEqual(inbox[0].message_id, sent.message_id)
        reply = self.supplier.reply(inbox[0], "Confirmed.")
        self.assertEqual(reply.in_reply_to, sent.message_id)
        self.assertEqual(reply.thread_id, sent.thread_id)
        self.assertEqual(len(self.clerk.inbox()), 1)

    def test_harness_draft_uses_memory(self):
        self.clerk.remember("current_invoice", {"number": "INV-9", "amount": "$10"})
        m = self.supplier.send("ap-clerk@agents.local", "Q", "What invoice?")
        draft = self.clerk.draft_reply(self.clerk.inbox()[0])
        self.assertIn("INV-9", draft)

    def test_harness_switch_preserves_identity_memory_thread_record(self):
        self.clerk.remember("k", "v")
        m1 = self.clerk.send("supplier@vendor.local", "T", "hello")
        before_memory = self.clerk.memory()
        before_events = self.clerk.record()
        before_thread = self.clerk.read_thread(m1.thread_id)

        self.clerk.attach_harness(MockHarness("harness-2", "model-b", style="template"))

        self.assertEqual(self.clerk.address, "ap-clerk@agents.local")
        self.assertEqual(self.clerk.identity.owner, "alice")
        self.assertEqual(self.clerk.memory(), before_memory)
        self.assertEqual(self.clerk.read_thread(m1.thread_id), before_thread)
        # The record only grew by the harness_switched event.
        after_events = self.clerk.record()
        self.assertEqual(len(after_events), len(before_events) + 1)
        self.assertEqual(after_events[-1]["type"], "harness_switched")
        self.assertEqual(
            after_events[-1]["payload"]["to"], {"harness": "harness-2", "model": "model-b"}
        )
        # Earlier events were not rewritten.
        self.assertEqual(after_events[:-1], before_events)

    def test_agent_still_works_after_switch(self):
        self.clerk.remember("current_invoice", {"number": "INV-7", "amount": "$5"})
        m1 = self.clerk.send("supplier@vendor.local", "T", "hello")
        m2 = self.supplier.reply(self.supplier.inbox()[0], "ok")
        self.clerk.attach_harness(MockHarness("harness-2", "model-b", style="template"))
        m3 = self.clerk.reply(self.clerk.inbox()[0])
        self.assertEqual(m3.thread_id, m1.thread_id)
        self.assertIn("INV-7", m3.body)

    def test_send_without_permission_is_denied(self):
        reader = make_agent(
            self.store, self.bus, "reader@agents.local", permissions=("draft",)
        )
        with self.assertRaises(PermissionDenied):
            reader.send("supplier@vendor.local", "T", "should not go out")
        self.assertEqual(self.bus.inbox("supplier@vendor.local"), [])

    def test_draft_without_permission_is_denied(self):
        sender = make_agent(
            self.store, self.bus, "sender@agents.local", permissions=("send",)
        )
        m = self.clerk.send("sender@agents.local", "T", "hi")
        with self.assertRaises(PermissionDenied):
            sender.draft_reply(sender.inbox()[0])


if __name__ == "__main__":
    unittest.main()
