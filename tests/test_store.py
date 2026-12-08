"""Store: persistence, append-only record, working memory."""

import os
import tempfile
import unittest

from agent_shared_memory.identity import AgentIdentity
from agent_shared_memory.store import Store


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".db")
        self.tmp.close()
        self.path = self.tmp.name

    def tearDown(self):
        try:
            os.unlink(self.path)
        except FileNotFoundError:
            pass

    def test_memory_persists_across_reopen(self):
        store = Store(self.path)
        ident = AgentIdentity("a@x.local", "alice", {"draft", "send"})
        store.register_agent(ident)
        store.remember("a@x.local", "invoice", {"number": "INV-1"})
        store.close()

        reopened = Store(self.path)
        try:
            self.assertEqual(reopened.recall("a@x.local", "invoice"), {"number": "INV-1"})
            self.assertEqual(
                reopened.get_agent("a@x.local"),
                AgentIdentity("a@x.local", "alice", {"draft", "send"}),
            )
        finally:
            reopened.close()

    def test_event_log_survives_reopen_and_stays_ordered(self):
        store = Store(self.path)
        store.register_agent(AgentIdentity("a@x.local", "alice", set()))
        store.append_event("a@x.local", "first", {"n": 1})
        store.append_event("a@x.local", "second", {"n": 2})
        store.close()

        reopened = Store(self.path)
        try:
            events = reopened.events("a@x.local")
            self.assertEqual([e["seq"] for e in events], [1, 2, 3])
            self.assertEqual(
                [e["type"] for e in events],
                ["agent_created", "first", "second"],
            )
        finally:
            reopened.close()

    def test_identity_cannot_silently_change(self):
        store = Store(":memory:")
        try:
            store.register_agent(AgentIdentity("a@x.local", "alice", {"draft"}))
            with self.assertRaises(ValueError):
                store.register_agent(AgentIdentity("a@x.local", "someone-else", {"draft"}))
            with self.assertRaises(ValueError):
                store.register_agent(AgentIdentity("a@x.local", "alice", {"send"}))
            # Re-registering the identical identity is a no-op.
            same = store.register_agent(AgentIdentity("a@x.local", "alice", {"draft"}))
            self.assertEqual(same.owner, "alice")
        finally:
            store.close()

    def test_memory_upsert_and_default(self):
        store = Store(":memory:")
        try:
            store.register_agent(AgentIdentity("a@x.local", "alice", set()))
            self.assertIsNone(store.recall("a@x.local", "missing"))
            self.assertEqual(store.recall("a@x.local", "missing", "dflt"), "dflt")
            store.remember("a@x.local", "k", "v1")
            store.remember("a@x.local", "k", "v2")
            self.assertEqual(store.recall("a@x.local", "k"), "v2")
            self.assertEqual(store.memory_all("a@x.local"), {"k": "v2"})
        finally:
            store.close()

    def test_no_update_or_delete_api_on_events(self):
        # The Store exposes no method that mutates an existing event.
        self.assertFalse(hasattr(Store, "update_event"))
        self.assertFalse(hasattr(Store, "delete_event"))


if __name__ == "__main__":
    unittest.main()
