"""The local approval window.

The owner runs `unibrain review_window` in their own terminal. It serves one page on 127.0.0.1
behind a random token in the URL: every pending proposal with Approve and Reject buttons. An AI
client never gets the URL (it is printed only in the owner's terminal and opened in their
browser), and every form repeats the token, so a page elsewhere cannot post to it.
"""

from __future__ import annotations

import dataclasses
import html
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from brain.write import queue
from brain.write.review_format import html_table

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Uni-Brain review</title>
<style>body{{font:15px system-ui,sans-serif;max-width:760px;margin:2rem auto;padding:0 1rem}}
.p{{border:1px solid #ccc;border-radius:8px;padding:.8rem 1rem;margin:.8rem 0}}
table{{border-collapse:collapse;width:100%}}
th,td{{border:1px solid #ccc;padding:.4rem;text-align:left;
white-space:pre-wrap;overflow-wrap:anywhere}}
button{{margin-right:.5rem;padding:.3rem .9rem}}pre{{white-space:pre-wrap;font-size:12px}}
.note{{color:#555}}</style></head><body><h1>Waiting for you</h1>
<p class="note">{note}</p>{items}</body></html>"""


def _items(root: Path, token: str) -> str:
    pending = queue.list_proposals(root, queue.ProposalStatus.PENDING)
    if not pending:
        return "<p>Nothing is waiting.</p>"
    parts = []
    for item in pending:
        full = queue.get(root, item.id)
        data = dataclasses.asdict(full) if full is not None else {}
        detail = html.escape(json.dumps(data, default=str, indent=1)[:4000])
        parts.append(
            f'<div class="p"><b>{html.escape(item.summary or item.op)}</b><br>'
            f'<span class="note">{html.escape(item.by)} | {html.escape(str(item.created))}'
            f" | {html.escape(item.op)}</span>"
            + f"<p>Proposal: {html.escape(item.id)} | Status: {item.status.value}</p>"
            + html_table(item.review.get("rows", []))
            + f"<details><summary>Details</summary><pre>{detail}</pre></details>"
            f'<form method="post" action="/{token}/decide">'
            f'<input type="hidden" name="token" value="{token}">'
            f'<input type="hidden" name="id" value="{html.escape(item.id)}">'
            '<button name="do" value="approve">Approve</button>'
            '<button name="do" value="reject">Reject</button>'
            '<input name="reason" placeholder="Reason (optional)"></form></div>'
        )
    return "".join(parts)


def handler(root: Path, token: str) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        note = "Approvals here are yours alone. Close the terminal to stop the window."

        def _page(self, note: str) -> None:
            body = PAGE.format(note=html.escape(note), items=_items(root, token)).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path != f"/{token}":
                self.send_error(404)
                return
            self._page(self.note)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            form = parse_qs(self.rfile.read(min(length, 10_000)).decode())
            value = {key: items[0] for key, items in form.items()}
            if self.path != f"/{token}/decide" or not secrets.compare_digest(
                value.get("token", ""), token
            ):
                self.send_error(403)
                return
            proposal_id, action = value.get("id", ""), value.get("do")
            if action == "approve":
                done = queue.approve(root, proposal_id, by=queue.OWNER)
                note = f"Approved: {done.summary}" + (
                    f" (stale: {done.reason})" if done.status is queue.ProposalStatus.STALE else ""
                )
            elif action == "reject":
                done = queue.reject(
                    root, proposal_id, by=queue.OWNER, reason=value.get("reason", "")
                )
                note = f"Rejected: {done.summary}"
            else:
                self.send_error(400)
                return
            self._page(note)

        def log_message(self, format: str, *args: object) -> None:
            return

    return Handler


def serve(root: Path, *, open_browser: bool = True) -> None:
    token = secrets.token_urlsafe(24)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler(root, token))
    url = f"http://127.0.0.1:{server.server_port}/{token}"
    print(f"Review window: {url}\nPress Ctrl+C to close it.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
