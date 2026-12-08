"""CLI: drive an agent identity from the terminal.

Usage:
    python -m agent_shared_memory.cli --db agents.db create-agent ap-clerk@agents.local alice --permissions draft send
    python -m agent_shared_memory.cli --db agents.db send ap-clerk@agents.local supplier@vendor.local "Invoice INV-1042" "Please confirm..."
    python -m agent_shared_memory.cli --db agents.db inbox supplier@vendor.local
    python -m agent_shared_memory.cli --db agents.db thread <thread-id>
    python -m agent_shared_memory.cli --db agents.db serve [--port 8765]
    python -m agent_shared_memory.cli demo
"""

from __future__ import annotations

import argparse
import json
import sys

from .agent import Agent
from .bus import MessageBus
from .harness import MockHarness
from .identity import AgentIdentity
from .store import Store


def _open(db: str) -> tuple[Store, MessageBus]:
    store = Store(db)
    return store, MessageBus(store)


def _agent(store: Store, bus: MessageBus, address: str) -> Agent:
    identity = store.get_agent(address)
    if identity is None:
        raise SystemExit(f"unknown agent: {address} (create it first)")
    return Agent(identity, store, bus, MockHarness("cli-harness", "mock-cli-1"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="agent-shared-memory")
    parser.add_argument("--db", default="agents.db", help="SQLite store path")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("create-agent")
    p.add_argument("address")
    p.add_argument("owner")
    p.add_argument("--permissions", nargs="*", default=["draft", "send"])

    p = sub.add_parser("send")
    p.add_argument("from_addr")
    p.add_argument("to_addr")
    p.add_argument("subject")
    p.add_argument("body")
    p.add_argument("--in-reply-to")

    p = sub.add_parser("inbox")
    p.add_argument("address")

    p = sub.add_parser("thread")
    p.add_argument("thread_id")

    p = sub.add_parser("memory")
    p.add_argument("address")

    p = sub.add_parser("serve")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)

    sub.add_parser("demo")

    args = parser.parse_args(argv)

    if args.cmd == "demo":
        from .demo import run_demo

        return 0 if run_demo() else 1

    store, bus = _open(args.db)
    try:
        if args.cmd == "create-agent":
            identity = AgentIdentity(
                address=args.address,
                owner=args.owner,
                permissions=set(args.permissions),
            )
            store.register_agent(identity)
            print(json.dumps(identity.to_dict(), indent=2))
        elif args.cmd == "send":
            agent = _agent(store, bus, args.from_addr)
            msg = agent.send(
                args.to_addr, args.subject, args.body, in_reply_to=args.in_reply_to
            )
            print(json.dumps(msg.to_dict(), indent=2))
        elif args.cmd == "inbox":
            for m in bus.inbox(args.address):
                print(f"{m.message_id} | {m.from_addr} -> {m.to_addr} | {m.subject}")
        elif args.cmd == "thread":
            for m in bus.thread(args.thread_id):
                print(f"[{m.message_id}] {m.from_addr}: {m.subject}\n{m.body}\n---")
        elif args.cmd == "memory":
            print(json.dumps(store.memory_all(args.address), indent=2))
        elif args.cmd == "serve":
            from .server import serve

            serve(store, args.host, args.port)
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
