# agent-shared-memory

A minimal, self-hosted reference implementation of the scheme in the
AgentMail newsletter **"Single-player harnesses are doomed to fail"**
(AgentNews #38, 2026-11-19): separate an agent's **identity** from its
**harness**, keep the record in an append-only log, and let agents talk
with **email semantics** so the record lives outside any single transcript.

## The problem

A single-player harness holds everything: the agent's memory, credentials
and history. That is fine for a bug fix you watch, but not for work that
runs for weeks and involves other people — and the moment you switch
harness or model, the agent loses everything it knew.

## The scheme (as implemented here)

| Newsletter idea | This project |
|---|---|
| Identity never changes | `AgentIdentity`: a frozen address + owner + permissions. Re-registering the same address with different owner/permissions is rejected. |
| Model changes per task, harness per job | `Harness` is a swappable backend (`MockHarness` stands in for a real model). `Agent.attach_harness()` swaps the glove; the hand stays the same. |
| A record someone else can trust | `Store.events`: an append-only log (insert-only, no update/delete API). |
| The address is email | `MessageBus`: every message has a `Message-ID`; replies chain via `In-Reply-To` / `References`, so a thread is a verifiable chain, not one process's transcript. |
| Inbox any harness can call | SQLite store + a small HTTP API (`server.py`) and CLI (`cli.py`). Any harness that opens the same store (or speaks HTTP) sees the same identity, memory and record. |

Delivery is local (SQLite) so the demo runs with no network and no keys.
A real SMTP/IMAP transport plugs in through the `MailTransport`
interface; the bus only calls `transport.deliver(message)`.

## Quickstart

Requires Python 3.11+ and nothing else (stdlib only).

```bash
# Run the demo: two agents, a multi-day thread, a harness switch midway
python -m agent_shared_memory.cli demo

# Run the tests
python -m unittest discover -s tests -v

# Use the CLI
python -m agent_shared_memory.cli --db agents.db create-agent ap-clerk@agents.local alice --permissions draft send
python -m agent_shared_memory.cli --db agents.db send ap-clerk@agents.local supplier@vendor.local "Invoice INV-1042" "Please confirm..."
python -m agent_shared_memory.cli --db agents.db inbox supplier@vendor.local

# Serve the HTTP API (any harness can drive the same identity)
python -m agent_shared_memory.cli --db agents.db serve --port 8765
```

## What the demo proves

An accounts-payable clerk and a supplier exchange messages over a
simulated multi-day thread. Midway, the clerk's model/harness is switched
(`claude-code`/`opus-5.5` → `codex`/`gpt-5.2`). The demo then checks:

1. identity unchanged across the switch,
2. memory survived the switch,
3. the thread is one continuous chain (same `thread_id`),
4. the `References` chain is intact (email semantics),
5. the append-only record is complete and in order,
6. the record also exists outside the clerk (supplier's inbox),
7. the post-switch reply used pre-switch memory.

## Architecture

```
agent_shared_memory/
  identity.py   frozen AgentIdentity (address, owner, permissions)
  store.py      SQLite: agents, append-only events, memory, messages
  bus.py        email-style messaging; MailTransport interface
  harness.py    Harness protocol + MockHarness (stand-in model backends)
  agent.py      Agent: identity + store + bus, driven by a harness
  server.py     stdlib HTTP API (ThreadingHTTPServer)
  cli.py        CLI: create-agent, send, inbox, thread, memory, serve, demo
  demo.py       the proof: multi-day thread + mid-thread harness switch
tests/          unittest: threading, store, identity, agent
```

## Design notes

- **Permissions are enforced at the edge.** An identity without `send`
  cannot send; one without `draft` cannot draft. An agent can ignore an
  instruction in its context window; it cannot use a permission it was
  never given.
- **The store is the shared memory.** Nothing about an agent lives inside
  a harness process, so a harness crash (or replacement) loses nothing.
- **No framework, no dependencies.** SQLite + stdlib `http.server` +
  `unittest`. The point is the scheme, not the scaffolding.

## License

MIT — see [LICENSE](LICENSE).
