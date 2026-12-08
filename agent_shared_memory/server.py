"""Small HTTP API over the shared store (stdlib only).

Any harness — any model backend, any language that speaks HTTP — can
drive the same agent identity through this API. The server holds no agent
state of its own; everything lives in the SQLite store.

Endpoints (JSON in, JSON out):
    GET  /agents                          list identities
    POST /agents                          create identity {address, owner, permissions[]}
    GET  /agents/<address>/memory         working memory
    GET  /agents/<address>/events         append-only record
    POST /agents/<address>/memory         {key, value}
    POST /agents/<address>/harness        switch harness {harness, model, style}
    POST /messages                        send {from, to, subject, body, in_reply_to?}
    GET  /inbox?address=<addr>            inbox, newest first
    GET  /threads/<thread_id>             whole thread, oldest first
"""

from __future__ import annotations

import json
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .agent import Agent, PermissionDenied
from .bus import MessageBus
from .harness import MockHarness
from .identity import AgentIdentity
from .store import Store


def build_server(store: Store, host: str = "127.0.0.1", port: int = 8765):
    bus = MessageBus(store)
    agents: dict[str, Agent] = {}

    def get_agent(address: str) -> Agent:
        if address not in agents:
            identity = store.get_agent(address)
            if identity is None:
                raise KeyError(address)
            agents[address] = Agent(
                identity, store, bus, MockHarness("http-harness", "mock-http-1")
            )
        return agents[address]

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *args):  # keep stdout clean
            pass

        # -- helpers ------------------------------------------------------
        def _send_json(self, status: int, payload) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if not length:
                return {}
            return json.loads(self.rfile.read(length) or b"{}")

        def _route(self):
            parsed = urllib.parse.urlparse(self.path)
            return parsed.path.rstrip("/"), urllib.parse.parse_qs(parsed.query)

        # -- verbs ----------------------------------------------------------
        def do_GET(self):
            path, query = self._route()
            try:
                if path == "/agents":
                    self._send_json(200, [a.to_dict() for a in store.list_agents()])
                elif path.startswith("/agents/") and path.endswith("/memory"):
                    addr = urllib.parse.unquote(path.split("/")[2])
                    self._send_json(200, get_agent(addr).memory())
                elif path.startswith("/agents/") and path.endswith("/events"):
                    addr = urllib.parse.unquote(path.split("/")[2])
                    self._send_json(200, get_agent(addr).record())
                elif path == "/inbox":
                    addr = query.get("address", [None])[0]
                    if not addr:
                        self._send_json(400, {"error": "address query param required"})
                        return
                    self._send_json(
                        200, [m.to_dict() for m in bus.inbox(addr)]
                    )
                elif path.startswith("/threads/"):
                    tid = urllib.parse.unquote(path.split("/")[2])
                    self._send_json(200, [m.to_dict() for m in bus.thread(tid)])
                else:
                    self._send_json(404, {"error": "not found"})
            except KeyError as exc:
                self._send_json(404, {"error": f"unknown agent: {exc}"})

        def do_POST(self):
            path, _ = self._route()
            body = self._read_json()
            try:
                if path == "/agents":
                    identity = AgentIdentity(
                        address=body["address"],
                        owner=body["owner"],
                        permissions=set(body.get("permissions", [])),
                    )
                    store.register_agent(identity)
                    self._send_json(201, identity.to_dict())
                elif path.startswith("/agents/") and path.endswith("/memory"):
                    addr = urllib.parse.unquote(path.split("/")[2])
                    agent = get_agent(addr)
                    agent.remember(body["key"], body["value"])
                    self._send_json(200, agent.memory())
                elif path.startswith("/agents/") and path.endswith("/harness"):
                    addr = urllib.parse.unquote(path.split("/")[2])
                    agent = get_agent(addr)
                    agent.attach_harness(
                        MockHarness(
                            body.get("harness", "http-harness"),
                            body.get("model", "mock-http-1"),
                            body.get("style", "echo"),
                        )
                    )
                    self._send_json(
                        200,
                        {"harness": agent.harness.name, "model": agent.harness.model},
                    )
                elif path == "/messages":
                    agent = get_agent(body["from"])
                    msg = agent.send(
                        body["to"],
                        body["subject"],
                        body["body"],
                        in_reply_to=body.get("in_reply_to"),
                    )
                    self._send_json(201, msg.to_dict())
                else:
                    self._send_json(404, {"error": "not found"})
            except KeyError as exc:
                self._send_json(404, {"error": f"unknown agent: {exc}"})
            except PermissionDenied as exc:
                self._send_json(403, {"error": str(exc)})
            except (ValueError, KeyError) as exc:
                self._send_json(400, {"error": str(exc)})

    return ThreadingHTTPServer((host, port), Handler)


def serve(store: Store, host: str = "127.0.0.1", port: int = 8765) -> None:
    server = build_server(store, host, port)
    print(f"agent-shared-memory API on http://{host}:{port} (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
