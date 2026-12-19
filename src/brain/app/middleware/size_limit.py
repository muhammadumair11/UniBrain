"""Keep every response within the caller's byte limit."""

from brain.app.call import Call, Next
from brain.app.middleware.session_warning import CONSENT_PREVIEW
from brain.kernel.envelope import Envelope, bounded, encode, failure
from brain.kernel.io.lock import LockBusyError
from brain.write.queue.delivery import delivered
from brain.write.queue.models import ReviewError


def _continuation(call: Call, result: Envelope) -> None:
    session, data = call.session, result["data"]
    if not session.cli_resume or not result["ok"] or not isinstance(data, dict):
        return
    review = data.get("review") or {}
    own = (
        isinstance(review, dict)
        and review.get("status") == "pending"
        and review.get("approval", {}).get("session_id") == session.permission_session
    )
    action = data.get("mode") == "chat" and data.get("status") == "pending" and "digest" in data
    if own or action:
        data["resume_session"] = session.cli_resume


def middleware(call: Call, next: Next) -> Envelope:
    assert call.command is not None
    result = next(call)
    _continuation(call, result)
    if (
        call.command.response_limit == "fail"
        and CONSENT_PREVIEW not in call.notes
        and result["ok"]
        and len(encode(result)) > call.max_bytes
    ):
        return failure(
            "secret-response-limit",
            "The complete value exceeds the response limit.",
            "Increase max_bytes and request a new approval.",
        )
    if call.name in {"review list", "review show"} and result["ok"]:
        result = bounded(
            result,
            call.max_bytes,
            command=call.name,
            offset=call.args.get("offset", 0),
            fragment=call.args.get("fragment", 0),
        )
    else:
        result = bounded(result, call.max_bytes)
    data = result["data"]
    if result["ok"] and isinstance(data, dict) and isinstance(data.get("review"), dict):
        try:
            delivered(call.session.root, call.session.current(), data)
        except ReviewError as exc:
            return failure("review-order", str(exc), "Restart review show at offset 0.")
        except (OSError, ValueError, KeyError, LockBusyError):
            return failure(
                "review-progress",
                "Could not save review progress.",
                "Reopen the existing proposal with review show.",
            )
    return result
