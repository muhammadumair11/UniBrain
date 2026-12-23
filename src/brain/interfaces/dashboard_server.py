"""Serve UniBrain City, the read-only dashboard, for one local vault."""

import json
import secrets
import sqlite3
import webbrowser
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from brain.app.session import Session
from brain.index.store import IndexUnavailableError
from brain.interfaces.dashboard_page import city_snapshot, render_city
from brain.kernel.envelope import encode, json_value
from brain.kernel.types.resolve import load_registry
from brain.onboarding import gate
from brain.read import dashboard

_VIEWS = ("/", "/city", "/city-data", "/record")


def _unknown_request(path: str, base: str) -> bool:
    url = urlsplit(path)
    return bool(url.netloc or url.scheme or url.path not in {base + view for view in _VIEWS})


def _view_response(
    root: Path, view: str, args: dict[str, list[str]], session: Session
) -> tuple[int, str, str]:
    """Return the status, body and media type for one dashboard view."""
    index = session.index
    if blocked := gate.check(root, "dashboard", index=index):
        return 423, encode(blocked), "application/json"
    registry = load_registry(root)
    if view == "/city-data":
        graph = city_snapshot(index, registry)
        if args.get("version") == [graph["version"]]:
            return 200, "null", "application/json"
        return 200, json.dumps(graph, allow_nan=False), "application/json"
    if view == "/record":
        data = dashboard.record_source(index, registry, args.get("path", [""])[0])
        if data is None:
            return 404, "Record unavailable.", "text/plain"
        return 200, encode(json_value(data)), "application/json"
    return 200, render_city(index, registry), "text/html"


def handler(root: Path, token: str, authority: str) -> type[BaseHTTPRequestHandler]:
    base = f"/{token}"

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, body: str, media_type: str = "text/plain") -> None:
            payload = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{media_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "font-src data:; img-src data:; connect-src 'self'; "
                "worker-src blob:; base-uri 'none'; frame-ancestors 'none'; ",
            )
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            if self.headers.get_all("Host") != [authority]:
                self.reply(403, "Open the local dashboard URL printed by UniBrain.")
                return
            try:
                if _unknown_request(self.path, base):
                    self.reply(404, "Not found.")
                    return
                url = urlsplit(self.path)
                args = parse_qs(url.query, max_num_fields=4)
                # One request is one operation: its own session and index handle, so every
                # view and the gate share one refresh, as a command does.
                session = Session(root, "ai:dashboard")
                with session.indexing():
                    self.read_view(url.path.removeprefix(base), args, session)
            except (BrokenPipeError, ConnectionResetError):
                return
            except ValueError:
                self.reply(400, "Invalid dashboard request.")
            except (OSError, sqlite3.Error, IndexUnavailableError):
                self.reply(503, "UniBrain could not read the vault. Refresh to retry.")

        def read_view(self, view: str, args: dict[str, list[str]], session: Session) -> None:
            self.reply(*_view_response(root, view, args, session))

        def log_message(self, format: str, *args: object) -> None:
            pass

    return Handler


def serve(root: Path, *, open_browser: bool = True) -> None:
    """Bind a loopback-only server for the selected vault until the launcher exits."""
    token = secrets.token_urlsafe(32)
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        authority = f"127.0.0.1:{server.server_port}"
        server.RequestHandlerClass = handler(root, token, authority)
        url = f"http://{authority}/{token}/city"
        print(f"UniBrain City: {url}\nPress Ctrl+C to close it.", flush=True)
        if open_browser:
            webbrowser.open(url)
        with suppress(KeyboardInterrupt):
            server.serve_forever()
