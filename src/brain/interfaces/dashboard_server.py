"""Serve the read-only UniBrain Atlas for one local vault."""

import datetime as dt
import json
import secrets
import sqlite3
import webbrowser
from contextlib import suppress
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import parse_qs, quote, urlsplit

from brain.app.session import Session
from brain.features.onboarding.commands import onboarding
from brain.features.skills.commands import skills_list
from brain.index.store import Index, IndexUnavailableError
from brain.interfaces.dashboard_page import city_snapshot, render, render_city
from brain.kernel.envelope import encode, json_value
from brain.kernel.types import Registry
from brain.kernel.types.resolve import load_registry
from brain.onboarding import gate
from brain.read import dashboard

_VIEWS = (
    "/",
    "/city",
    "/city-data",
    "/record",
    "/activity",
    "/skills",
    "/history",
    "/file",
    "/health",
    "/reflection",
    "/onboarding",
    "/garden",
)
_SKILL_FIELDS = ("name", "description", "writes", "outbound", "tools", "risk")
_PROGRESS_FIELDS = ("status", "complete", "total", "next", "sections", "track")


def _unknown_request(path: str, base: str) -> bool:
    url = urlsplit(path)
    return bool(url.netloc or url.scheme or url.path not in {base + view for view in _VIEWS})


def _file_reply(
    index: Index, registry: Registry, path: str, args: dict[str, list[str]]
) -> tuple[bytes, str, str] | None:
    """Return the file body, media type and disposition, or None when it is unavailable."""
    item = dashboard.attachment(index, registry, path)
    if item is None:
        return None
    body, media, filename = item
    mode = "attachment" if "download" in args or filename.lower().endswith(".docx") else "inline"
    return body, media, f"{mode}; filename*=UTF-8''{quote(filename)}"


def _onboarding_data(session: Session) -> dict[str, Any]:
    progress = onboarding(session)["data"]
    return {key: progress[key] for key in _PROGRESS_FIELDS if key in progress}


def _skills_data(session: Session) -> dict[str, Any]:
    skills = skills_list(session)["data"]["skills"]
    return {
        "skills": [{key: skill[key] for key in _SKILL_FIELDS} for skill in skills if skill["ok"]],
    }


def _activity_data(index: Index, registry: Registry, args: dict[str, list[str]]) -> dict[str, Any]:
    if "date" not in args:
        return dashboard.overview(index, registry, dt.date.today(), 10)
    metric = args.get("metric", ["created"])[0]
    offset = int(args.get("offset", ["0"])[0])
    if metric not in {"created", "last_updated"} or offset < 0:
        raise ValueError("Invalid activity filter")
    return dashboard.activity_evidence(
        index,
        registry,
        dt.date.fromisoformat(args["date"][0]),
        cast(Literal["created", "last_updated"], metric),
        offset=offset,
        limit=20,
    )


def _view_data(
    view: str,
    args: dict[str, list[str]],
    session: Session,
    index: Index,
    registry: Registry,
) -> dict[str, Any]:
    if view == "/health":
        return dashboard.health(index, registry)
    if view == "/reflection":
        return dashboard.reflection(index, registry)
    if view == "/garden":
        return dashboard.garden_suggestions(index, registry)
    if view == "/onboarding":
        return _onboarding_data(session)
    if view == "/skills":
        return _skills_data(session)
    return _activity_data(index, registry, args)


def _view_response(
    root: Path, view: str, args: dict[str, list[str]], session: Session
) -> tuple[int, str | bytes, str, str | None]:
    """Return the status, body, media type and disposition for one dashboard view."""
    index = session.index
    if blocked := gate.check(root, "dashboard", index=index):
        return 423, encode(blocked), "application/json", None
    registry = load_registry(root)
    if view == "/city-data":
        graph = city_snapshot(index, registry)
        if args.get("version") == [graph["version"]]:
            return 200, "null", "application/json", None
        return 200, json.dumps(graph, allow_nan=False), "application/json", None
    if view == "/city":
        return 200, render_city(index, registry), "text/html", None
    if view == "/":
        return 200, render(index, registry, live=True), "text/html", None
    path = args.get("path", [""])[0]
    if view == "/file":
        file_reply = _file_reply(index, registry, path, args)
        if file_reply is None:
            return 404, "Registered file unavailable.", "text/plain", None
        body, media, disposition = file_reply
        return 200, body, media, disposition
    if view in {"/record", "/history"}:
        data = (
            dashboard.record_source(index, registry, path)
            if view == "/record"
            else dashboard.revision_history(index, registry, path)
        )
        if data is None:
            return 404, "Record unavailable.", "text/plain", None
    else:
        data = _view_data(view, args, session, index, registry)
    return 200, encode(json_value(data)), "application/json", None


def _review_response(
    root: Path, path: str, headers: Message, base: str, authority: str
) -> tuple[int, str, str]:
    # A launcher only: Atlas still exposes no record write or decision endpoint.
    if (
        path != base + "/review"
        or headers.get_all("Host") != [authority]
        or headers.get("Origin") != "http://" + authority
    ):
        return 403, "Open owner review from this Atlas page.", "text/plain"
    if gate.check(root, "dashboard", index=None):
        return 423, "Complete onboarding before opening Atlas.", "text/plain"
    return (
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
            city: bool = False,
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
            worker_policy = "worker-src blob:; " if city else ""
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
                "font-src data:; img-src data:; connect-src 'self'; "
                "base-uri 'none'; frame-ancestors 'none'; " + worker_policy,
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
            status, body, media, disposition = _view_response(root, view, args, session)
            self.reply(status, body, media, disposition=disposition, city=view == "/city")

        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_POST(self) -> None:
            status, body, media = _review_response(root, self.path, self.headers, base, authority)
            self.reply(status, body, media)

    return Handler


def serve(root: Path, *, open_browser: bool = True, city: bool = False) -> None:
    """Bind a loopback-only server for the selected vault until the launcher exits."""
    token = secrets.token_urlsafe(32)
    with ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler) as server:
        authority = f"127.0.0.1:{server.server_port}"
        server.RequestHandlerClass = handler(root, token, authority)
        url = f"http://{authority}/{token}/"
        if city:
            url += "city"
        name = "City" if city else "Atlas"
        print(f"UniBrain {name}: {url}\nPress Ctrl+C to close it.", flush=True)
        if open_browser:
            webbrowser.open(url)
        with suppress(KeyboardInterrupt):
            server.serve_forever()
