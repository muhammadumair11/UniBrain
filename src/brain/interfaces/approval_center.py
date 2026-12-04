"""Password-authenticated loopback owner UI; launch is safe for AI, decisions are not.

No bearer credential is returned to a caller or placed in the launch URL. The
owner enters the existing vault password directly in the browser. Sessions and
CSRF credentials live only in this process and the owner's browser.
"""

import html
import http.client
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import webbrowser
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from brain.agency.operations import fingerprint
from brain.agency.permissions import digest
from brain.core import fileio
from brain.core.lock import vault_lock
from brain.interfaces import approval_bridge, approval_views
from brain.secrets import store
from brain.write import queue
from brain.write.review_format import html_table

SESSION_SECONDS = 900
LIFETIME_SECONDS = 3600
COOKIE = "unibrain_owner"
DISCOVERY = "_brain/runtime/approval-center.json"
STYLE = """
body{font:16px system-ui,sans-serif;max-width:1000px;margin:2rem auto;padding:0 1rem;
color:#172434;background:#f5f7fb}article,section{background:white;padding:1.2rem;
margin:1rem 0;border:1px solid #ccd5e0;border-radius:12px}table{border-collapse:collapse;
width:100%;font-size:.9rem}td,th{border:1px solid #ccd5e0;padding:.5rem;text-align:left;
white-space:pre-wrap;overflow-wrap:anywhere}button,input{font:inherit;padding:.55rem;
margin:.4rem .4rem .4rem 0}button{cursor:pointer}button:focus,a:focus,input:focus{
outline:3px solid #2463eb}pre{white-space:pre-wrap;overflow-wrap:anywhere}
.scroll{overflow:auto}.status{padding:1rem;background:#e6edf8}a{color:#174db0}
.field{display:block;margin:.7rem 0}.field input,.field textarea,.field select{
display:block;width:95%;font:inherit;padding:.5rem}fieldset{margin:1rem 0}
"""


def launch(root: Path, proposal_id: str) -> dict[str, Any]:
    """Start a detached finite-lived review process; expose no decision credentials."""
    if proposal_id and queue.get(root, proposal_id) is None:
        raise KeyError(proposal_id)
    if fileio.read_text(root, store.CONFIG) is None:
        return {
            "opened": False,
            "next_action": "Use the existing owner review window.",
            "reason": "Browser unlock requires the configured vault master password.",
        }
    if approval_bridge.active(root):
        return approval_bridge.request(root, proposal_id)
    if approval_bridge.read(root).get("owner_service"):
        service = approval_bridge.status(root)
        if service["state"] == "starting":
            return approval_bridge.request(root, proposal_id)
        return {
            "opened": False,
            "launch_requested": False,
            "service": approval_bridge.status(root),
            "next_action": "Start the owner approval service once locally; this sandbox "
            "can then request browser reviews through the file mailbox.",
        }
    port = running_port(root)
    if port is not None:
        opened = webbrowser.open(f"http://127.0.0.1:{port}/?proposal={proposal_id}")
        return {
            "opened": bool(opened),
            "reused": True,
            "proposal_id": proposal_id,
            "next_action": "Review in the local browser; unlock if the session expired.",
        }
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    subprocess.Popen(
        [
            sys.executable,
            "-m",
            "brain.interfaces.approval_center",
            str(root.resolve()),
            proposal_id,
        ],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
        close_fds=True,
        start_new_session=os.name != "nt",
    )
    return {
        "opened": False,
        "launch_requested": True,
        "proposal_id": proposal_id,
        "next_action": "Unlock the local approval page in your browser. "
        "Use review show to check the decision; no terminal approval is needed.",
        "lifetime_minutes": LIFETIME_SECONDS // 60,
    }


def running_port(root: Path) -> int | None:
    """Discovery holds public process identity only, never approval credentials."""
    try:
        raw = fileio.read_text(root, DISCOVERY)
        state = json.loads(raw or "{}")
        port = state.get("port")
        if type(port) is not int or not 1 <= port <= 65535:
            return None
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            conn.request("GET", "/health")
            response = conn.getresponse()
            actual = json.loads(response.read(1000))
            if response.status == 200 and actual.get("instance") == state.get("instance"):
                return port
        finally:
            conn.close()
    except (OSError, ValueError, http.client.HTTPException, AttributeError):
        pass
    return None


class Center:
    def __init__(self, root: Path, focus: str):
        self.root = root
        self.focus = focus
        self.login_csrf = secrets.token_urlsafe(32)
        self.sessions: dict[str, tuple[str, float]] = {}
        self.lock = threading.RLock()
        self.attempts = 0
        self.blocked_until = 0.0
        self.instance = secrets.token_hex(24)
        self.last_request = ""
        self.last_error = ""
        self.auth_fingerprint = fingerprint(fileio.read_text(root, store.CONFIG))

    def session(self, header: str) -> tuple[str, str] | None:
        current = fingerprint(fileio.read_text(self.root, store.CONFIG))
        with self.lock:
            if current != self.auth_fingerprint:
                self.sessions.clear()
                self.auth_fingerprint = current
                self.login_csrf = secrets.token_urlsafe(32)
        cookie = SimpleCookie()
        try:
            cookie.load(header)
            key = cookie[COOKIE].value
        except (KeyError, ValueError, CookieError):
            return None
        with self.lock:
            record = self.sessions.get(key)
            if record and record[1] > time.monotonic():
                return key, record[0]
            self.sessions.pop(key, None)
        return None

    def page(self, csrf: str | None, note: str = "") -> str:
        title = "UniBrain approval center"
        result = f"<h1>{title}</h1><p role='status' class='status'>{html.escape(note)}</p>"
        if csrf is None:
            return result + (
                "<section><h2>Unlock owner review</h2><p>Enter your vault master password "
                "here. Keep it out of chat. This session locks after 15 minutes.</p>"
                "<form method='post' action='/unlock'>"
                f"<input type='hidden' name='csrf' value='{self.login_csrf}'>"
                "<label>Master password <input type='password' name='password' required "
                "autocomplete='current-password' maxlength='1024'></label>"
                "<button>Unlock</button></form></section>"
            )
        result += (
            f"<form method='post' action='/lock'><input type='hidden' name='csrf' "
            f"value='{csrf}'><button>Lock review</button></form>"
            "<p><a href='/'>Refresh pending proposals</a></p>"
            "<nav><a href='#permissions'>Permission settings</a> | "
            "<a href='#tasks'>Tasks and undo</a></nav>"
        )
        pending = queue.list_proposals(self.root)
        pending.sort(key=lambda p: p.id != self.focus)
        if not pending:
            result += "<section>Nothing is waiting for approval.</section>"
        for proposal in pending:
            identifier = html.escape(proposal.id)
            result += (
                f"<article id='{identifier}'><h2>{html.escape(proposal.summary)}</h2>"
                f"<p>{html.escape(proposal.by)} · {identifier} · Pending</p>"
                "<div class='scroll'>"
                + html_table(proposal.review.get("rows", []))
                + "</div><details><summary>Complete changes</summary>"
            )
            for item in proposal.files:
                result += (
                    f"<h3>{html.escape(item.path)}</h3><pre>{html.escape(queue._diff(item))}</pre>"
                )
            result += (
                "</details><form method='post' action='/decide'>"
                f"<input type='hidden' name='csrf' value='{csrf}'>"
                f"<input type='hidden' name='id' value='{identifier}'>"
                f"<input type='hidden' name='digest' value='{digest(proposal.files)}'>"
            )
            components = queue.groups(self.root, proposal)
            if len(components) > 1:
                result += (
                    "<fieldset><legend>Independent groups (linked records stay together)</legend>"
                )
                for group in components:
                    result += (
                        f"<label><input type='checkbox' name='group' value='{group['id']}'>"
                        f"{html.escape(', '.join(group['paths']))}</label><br>"
                    )
                result += (
                    "<button name='decision' value='approve_selected'>"
                    "Approve selected groups</button>"
                    "</fieldset>"
                )
            result += (
                "<label>Reason or requested changes <input name='reason' maxlength='2000'>"
                "</label><br><button name='decision' value='approve'>"
                "Approve all displayed changes</button>"
                "<button name='decision' value='reject'>Reject</button>"
                "<button name='decision' value='revise'>Request changes</button>"
                "</form></article>"
            )
            from brain.agency.permissions import chat_eligible

            if (
                proposal.details.get("approval_route", {}).get("mode", "local") == "local"
                and chat_eligible(self.root, proposal.op, proposal.files, proposal.details)[0]
            ):
                result += (
                    "<p>You can explicitly authorize chat review of a replacement containing "
                    "these exact changes. This saves no target records; the AI must still "
                    "show the replacement and ask for your confirmation.</p>"
                    + approval_views.form_start(
                        "/decide",
                        csrf,
                        id=proposal.id,
                        digest=digest(proposal.files),
                        decision="chat_route",
                    )
                    + "<button>Prepare these exact changes for chat review</button></form>"
                )
        result += (
            "<section><h2>Finish onboarding</h2><p>Only finish after all required "
            "answers and approvals are resolved. The engine checks them again.</p>"
            f"<form method='post' action='/finish'><input type='hidden' name='csrf' "
            f"value='{csrf}'><button>Confirm onboarding complete</button></form></section>"
        )
        history = [
            p
            for p in queue.list_proposals(self.root, None)
            if p.status is not queue.ProposalStatus.PENDING
        ][-20:]
        if history:
            result += "<section><h2>Recent decisions</h2><ul>"
            for proposal in reversed(history):
                result += (
                    "<li>"
                    + html.escape(
                        f"{proposal.status.value}: {proposal.summary}. {proposal.reason or ''}"
                    )
                    + "</li>"
                )
            result += "</ul></section>"
        result += approval_views.permission_forms(self.root, csrf)
        result += approval_views.onboarding_forms(self.root, csrf)
        result += "<div id='tasks'>" + approval_views.task_views(self.root, csrf) + "</div>"
        result += (
            approval_views.form_start("/stop", csrf)
            + "<button>Stop approval service</button></form>"
        )
        return result


def handler(center: Center) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        def origin(self) -> str:
            return f"http://127.0.0.1:{self.server.server_port}"  # type: ignore[attr-defined]

        def allowed(self, *, post: bool = False) -> bool:
            hosts = (
                self.headers.get_all("Host")
                if hasattr(self.headers, "get_all")
                else [self.headers.get("Host")]
            )
            if hosts != [self.origin().removeprefix("http://")]:
                return False
            source = self.headers.get("Origin")
            fetch = self.headers.get("Sec-Fetch-Site")
            if fetch == "cross-site" or (source is not None and source != self.origin()):
                return False
            return not post or source == self.origin()

        def render(self, note: str = "", cookie: str | None = None) -> None:
            with vault_lock(center.root, by="owner-review-read"):
                from brain.onboarding import gate

                session = center.session(self.headers.get("Cookie", ""))
                csrf = session[1] if session else None
                state = gate.status(center.root)
                if state.get("stage") in {
                    "obsidian",
                    "vault",
                    "vault-mismatch",
                    "vault-unavailable",
                    "repair",
                }:
                    center.sessions.clear()
                    content = (
                        "<h1>Review unavailable</h1><p>Reopen review for the configured vault "
                        "after local setup or repair.</p>"
                    )
                else:
                    content = center.page(csrf, note)
                page = (
                    "<!doctype html><html lang='en'><meta charset='utf-8'>"
                    "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                    "<title>UniBrain approval center</title>"
                    f"<style>{STYLE}</style><body>" + content + "</body></html>"
                )
            body = page.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; "
                "style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
            )
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.end_headers()
            self.wfile.write(body)

        def redirect(self, cookie: str) -> None:
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", cookie)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self) -> None:
            if not self.allowed():
                self.send_error(403)
                return
            path = urlsplit(self.path)
            if path.path == "/health":
                body = json.dumps({"instance": center.instance}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
                return
            if path.path == "/report":
                if center.session(self.headers.get("Cookie", "")) is None:
                    self.send_error(403)
                    return
                from brain.agency import operations
                from brain.interfaces.commands import Session

                identifier = parse_qs(path.query).get("id", [""])[0]
                try:
                    report = operations.report(Session(center.root, queue.OWNER), identifier)
                except (ValueError, KeyError):
                    self.send_error(404)
                    return
                body = json.dumps(report, ensure_ascii=False, indent=2).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="task-report.json"')
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(body)
                return
            if path.path != "/":
                self.send_error(404)
                return
            focused = parse_qs(path.query).get("proposal", [""])[0]
            if focused:
                try:
                    if queue.get(center.root, focused):
                        center.focus = focused
                except KeyError:
                    pass
            self.render()

        def do_POST(self) -> None:
            if not self.allowed(post=True):
                self.send_error(403)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 64_000:
                    self.send_error(413)
                    return
                form = parse_qs(self.rfile.read(size).decode(), max_num_fields=160)
                values = {key: items[0] for key, items in form.items() if len(items) == 1}
                for key in ("types", "operations", "chat_types"):
                    if key in form:
                        values[key] = "\n".join(form[key])
            except (ValueError, UnicodeError):
                self.send_error(400)
                return
            if self.path == "/unlock":
                with vault_lock(center.root, by="owner-unlock"):
                    self.unlock(values)
                return
            session = center.session(self.headers.get("Cookie", ""))
            if not session or not secrets.compare_digest(values.get("csrf", ""), session[1]):
                self.send_error(403)
                return
            if self.path == "/lock":
                with center.lock:
                    center.sessions.pop(session[0], None)
                self.redirect(f"{COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")
                return
            from brain.onboarding import gate

            if self.path != "/stop" and gate.check(center.root, "review approve"):
                self.send_error(403)
                return
            if self.path == "/stop":
                self.render("Approval service stopped. You can close this page.")
                threading.Thread(target=self.server.shutdown, daemon=True).start()
                return
            if self.path in {"/permissions", "/onboarding", "/task"}:
                try:
                    with vault_lock(center.root, by=queue.OWNER):
                        if center.session(self.headers.get("Cookie", "")) is None:
                            self.send_error(403)
                            return
                        note = self.owner_action(values)
                    self.render(note)
                except (ValueError, KeyError, queue.ReviewError):
                    self.render(
                        "Could not apply this choice. Check fields and refresh current state."
                    )
                return
            if self.path == "/finish":
                from brain.interfaces.commands import Session
                from brain.interfaces.dispatch import dispatch

                with vault_lock(center.root, by=queue.OWNER):
                    if center.session(self.headers.get("Cookie", "")) is None:
                        self.send_error(403)
                        return
                    result = dispatch(Session(center.root, queue.OWNER), "onboarding_finish", {})
                self.render(
                    "Onboarding complete."
                    if result["ok"]
                    else "Onboarding still has required steps. Return to the assistant."
                )
                return
            if self.path != "/decide":
                self.send_error(404)
                return
            try:
                with vault_lock(center.root, by=queue.OWNER):
                    if center.session(self.headers.get("Cookie", "")) is None:
                        self.send_error(403)
                        return
                    proposal = queue.get(center.root, values.get("id", ""))
                    if not proposal or digest(proposal.files) != values.get("digest"):
                        raise ValueError("Proposal changed. Refresh and review again.")
                    action, reason = values.get("decision"), values.get("reason", "")[:2000]
                    if action == "approve":
                        done = queue.approve(center.root, proposal.id, by=queue.OWNER)
                    elif action == "chat_route":
                        done = queue.renew(
                            center.root, proposal.id, by=queue.OWNER, allow_chat=True
                        )
                    elif action == "approve_selected":
                        children = queue.approve_groups(
                            center.root,
                            proposal.id,
                            form.get("group", []),
                            by=queue.OWNER,
                            expected_digest=values["digest"],
                        )
                        self.render("; ".join(p.status.value + ": " + p.summary for p in children))
                        return
                    elif action in {"reject", "revise"}:
                        if action == "revise" and not reason.strip():
                            raise ValueError("Describe the changes you want first.")
                        done = queue.reject(
                            center.root,
                            proposal.id,
                            by=queue.OWNER,
                            reason=("Changes requested: " if action == "revise" else "") + reason,
                        )
                    else:
                        raise ValueError("Choose an available decision.")
                self.render(f"{done.status.value}: {done.summary}. {done.reason or ''}")
            except (KeyError, ValueError, queue.ReviewError):
                self.render("The decision could not be applied. Refresh and review its status.")

        def owner_action(self, values: dict[str, str]) -> str:
            from brain.agency import operations
            from brain.interfaces.commands import Session
            from brain.interfaces.dispatch import dispatch

            if self.path == "/permissions":
                return approval_views.permission_action(center.root, values)
            owner = Session(center.root, queue.OWNER)
            if self.path == "/onboarding":
                result = dispatch(
                    owner,
                    "onboarding_decide",
                    {"item": values.get("item", ""), "decision": values.get("decision", "")},
                )
                return (
                    "Onboarding choice recorded."
                    if result["ok"]
                    else "This item still requires an answer."
                )
            if values.get("action") == "cancel":
                operations.cancel(owner, values["operation_id"])
                return (
                    "Task stopped; pending proposals cancelled. Applied changes remain in history."
                )
            if values.get("action") == "undo":
                operations.undo(owner, values["operation_id"])
                return "Review the exact grouped reversal above before approving it."
            raise ValueError("Unsupported owner action.")

        def unlock(self, values: dict[str, str]) -> None:
            center.session("")
            with center.lock:
                if (
                    not secrets.compare_digest(values.get("csrf", ""), center.login_csrf)
                    or time.monotonic() < center.blocked_until
                ):
                    self.send_error(403)
                    return
                try:
                    if not 1 <= len(values.get("password", "")) <= 1024:
                        raise store.SecretStoreError("Invalid password input.")
                    store.authenticate(center.root, values.get("password", ""))
                except store.SecretStoreError:
                    center.attempts += 1
                    if center.attempts >= 5:
                        center.blocked_until = time.monotonic() + 60
                        center.attempts = 0
                    self.render("Could not unlock owner review. Check the password and try again.")
                    return
                key, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                center.sessions[key] = (csrf, time.monotonic() + SESSION_SECONDS)
                center.attempts = 0
            self.redirect(
                f"{COOKIE}={key}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_SECONDS}"
            )

        def log_message(self, format: str, *args: object) -> None:
            pass

    return Handler


def serve(
    root: Path, focus: str = "", *, owner_service: bool = False, open_browser: bool = True
) -> None:
    center = Center(root, focus)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler(center)) as server:
        server.daemon_threads = True
        with vault_lock(root, by="review-service"):
            previous = fileio.read_text(root, DISCOVERY)
            state = json.dumps(
                {"port": server.server_port, "instance": center.instance, "pid": os.getpid()}
            )
            if previous is None:
                fileio.write_new(root, DISCOVERY, state)
            else:
                fileio.replace(root, DISCOVERY, state)
        stopped = threading.Event()

        def poll_requests() -> None:
            while not stopped.is_set():
                try:
                    from brain.onboarding import installation

                    if installation.bound_vault() != root.resolve():
                        center.sessions.clear()
                        server.shutdown()
                        return
                    current = approval_bridge.read(root)
                    if current.get("instance") not in {None, center.instance}:
                        server.shutdown()
                        return
                    approval_bridge.consume(root, center, server.server_port)
                    approval_bridge.publish(root, center, server.server_port)
                except (OSError, ValueError):
                    center.last_error = "Review request could not be read; retry after refreshing."
                stopped.wait(1)

        worker = threading.Thread(target=poll_requests, daemon=True)
        if owner_service:
            approval_bridge.publish(root, center, server.server_port)
            worker.start()
        timer = threading.Timer(LIFETIME_SECONDS, server.shutdown)
        timer.daemon = True
        if not owner_service:
            timer.start()
        if open_browser:
            webbrowser.open(f"http://127.0.0.1:{server.server_port}/")
        try:
            server.serve_forever()
        finally:
            stopped.set()
            if owner_service:
                worker.join(timeout=2)
            timer.cancel()
            with vault_lock(root, by="review-service"):
                # Do not remove a newer service's discovery marker.
                if approval_bridge.read(root).get("instance") == center.instance:
                    fileio.vault_path(root, DISCOVERY).unlink(missing_ok=True)


if __name__ == "__main__":
    serve(
        Path(sys.argv[1]),
        sys.argv[2],
        owner_service="--owner-service" in sys.argv,
        open_browser="--background" not in sys.argv,
    )
