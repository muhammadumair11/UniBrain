"""Serve the read-only Uni-Brain Atlas for one local vault."""

import datetime as dt
import secrets
import sqlite3
import webbrowser
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal, cast
from urllib.parse import parse_qs, quote, urlsplit

from brain.index.store import IndexUnavailableError, command_scope
from brain.interfaces.commands import Session, onboarding, skills_list
from brain.interfaces.dashboard_page import render
from brain.interfaces.registry import load_registry
from brain.interfaces.response import encode, json_value
from brain.onboarding import gate
from brain.read import dashboard


def handler(root: Path, token: str, authority: str) -> type[BaseHTTPRequestHandler]:
    base = f"/{token}"

    class Handler(BaseHTTPRequestHandler):
        def reply(
            self,
            status: int,
            body: str | bytes,
            media_type: str = "text/plain",
            *,
            disposition: str | None = None,
        ) -> None:
            payload = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(status)
            content_type = f"{media_type}; charset=utf-8" if isinstance(body, str) else media_type
            self.send_header("Content-Type", content_type)
            if disposition:
                self.send_header("Content-Disposition", disposition)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "img-src data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self) -> None:
            if self.headers.get_all("Host") != [authority]:
                self.reply(403, "Open the local dashboard URL printed by Uni-Brain.")
                return
            try:
                url = urlsplit(self.path)
                if (
                    url.netloc
                    or url.scheme
                    or url.path
                    not in {
                        base + "/",
                        base + "/record",
                        base + "/activity",
                        base + "/skills",
                        base + "/history",
                        base + "/file",
                        base + "/health",
                        base + "/reflection",
                        base + "/onboarding",
                        base + "/garden",
                    }
                ):
                    self.reply(404, "Not found.")
                    return
                args = parse_qs(url.query, max_num_fields=4)
                with command_scope():
                    self.read_view(url.path.removeprefix(base), args)
            except (BrokenPipeError, ConnectionResetError):
                return
            except ValueError:
                self.reply(400, "Invalid dashboard request.")
            except (OSError, sqlite3.Error, IndexUnavailableError):
                self.reply(503, "Uni-Brain could not read the vault. Refresh to retry.")

        def read_view(self, view: str, args: dict[str, list[str]]) -> None:
            if blocked := gate.check(root, "dashboard"):
                self.reply(423, encode(blocked), "application/json")
                return
            registry = load_registry(root)
            if view == "/":
                self.reply(200, render(root, registry, live=True), "text/html")
                return
            path = args.get("path", [""])[0]
            if view == "/file":
                item = dashboard.attachment(root, registry, path)
                if item is None:
                    self.reply(404, "Registered file unavailable.")
                    return
                body, media, filename = item
                mode = (
                    "attachment"
                    if "download" in args or filename.lower().endswith(".docx")
                    else "inline"
                )
                self.reply(
                    200, body, media, disposition=f"{mode}; filename*=UTF-8''{quote(filename)}"
                )
                return
            if view in {"/record", "/history"}:
                data = (
                    dashboard.record_source(root, registry, path)
                    if view == "/record"
                    else dashboard.revision_history(root, registry, path)
                )
                if data is None:
                    self.reply(404, "Record unavailable.")
                    return
            elif view == "/health":
                data = dashboard.health(root, registry)
            elif view == "/reflection":
                data = dashboard.reflection(root, registry)
            elif view == "/garden":
                data = dashboard.garden_suggestions(root, registry)
            elif view == "/onboarding":
                progress = onboarding(Session(root, "ai:dashboard"))["data"]
                data = {
                    key: progress[key]
                    for key in ("status", "complete", "total", "next")
                    if key in progress
                }
            elif view == "/skills":
                skills = skills_list(Session(root, "ai:dashboard"))["data"]["skills"]
                data = {
                    "skills": [
                        {
                            key: skill[key]
                            for key in (
                                "name",
                                "description",
                                "writes",
                                "outbound",
                                "tools",
                                "risk",
                            )
                        }
                        for skill in skills
                        if skill["ok"]
                    ],
                }
            elif "date" not in args:
                data = dashboard.overview(root, registry, dt.date.today(), 10)
            else:
                metric = args.get("metric", ["created"])[0]
                offset = int(args.get("offset", ["0"])[0])
                if metric not in {"created", "last_updated"} or offset < 0:
                    raise ValueError("Invalid activity filter")
                data = dashboard.activity_evidence(
                    root,
                    registry,
                    dt.date.fromisoformat(args["date"][0]),
                    cast(Literal["created", "last_updated"], metric),
                    offset=offset,
                    limit=20,
                )
            self.reply(200, encode(json_value(data)), "application/json")

        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_POST(self) -> None:
            # A launcher only: Atlas still exposes no record write or decision endpoint.
            if (
                self.path != base + "/review"
                or self.headers.get_all("Host") != [authority]
                or self.headers.get("Origin") != "http://" + authority
            ):
                self.reply(403, "Open owner review from this Atlas page.")
                return
            if gate.check(root, "dashboard"):
                self.reply(423, "Complete onboarding before opening Atlas.")
                return
            self.reply(
                200,
                encode(
                    json_value(
                        {
                            "mode": "chat",
                            "next_action": (
                                "Ask your assistant to show pending proposals "
                                "and relay your decision in chat."
                            ),
                        }
                    )
                ),
                "application/json",
            )

    return Handler


def serve(root: Path, *, open_browser: bool = True) -> None:
    """Bind a loopback-only server for the selected vault until the launcher exits."""
    token = secrets.token_urlsafe(32)
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        authority = f"127.0.0.1:{server.server_port}"
        server.RequestHandlerClass = handler(root, token, authority)
        url = f"http://{authority}/{token}/"
        print(f"Uni-Brain Atlas: {url}\nPress Ctrl+C to close it.", flush=True)
        if open_browser:
            webbrowser.open(url)
        with suppress(KeyboardInterrupt):
            server.serve_forever()
