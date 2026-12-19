"""Charge gardener writes and proposals against the active garden plan's budget."""

from brain.app.call import Call, Next
from brain.kernel.envelope import Envelope, failure
from brain.kernel.io.lock import vault_lock


def middleware(call: Call, next: Next) -> Envelope:
    command, session = call.command, call.session
    assert command is not None
    if not (session.persistent and session.role == "gardener" and command.garden):
        return next(call)
    if command.garden == "refuse":
        return failure(
            "garden-rename",
            "Renaming can update multiple linked notes.",
            "Leave the suggested rename in the garden report for review.",
        )
    cost = len(call.args["records"]) if command.garden == "records" else 1
    with vault_lock(session.root, by=session.actor):
        remaining = session.garden_remaining
        if remaining is None or remaining < cost:
            return failure(
                "garden-budget",
                "This write exceeds the remaining garden budget.",
                "Run garden plan before writing, or report the remaining work for another run.",
            )
        result = next(call)
        proposal = (result["data"] or {}).get("proposal_id") if result["ok"] else None
        change = result["change_id"]
        if result["ok"] and (change or proposal):
            session.garden_remaining = remaining - cost
            ids = ", ".join(
                f"{label} {identifier}"
                for label, identifier in (("change", change), ("proposal", proposal))
                if identifier
            )
            session.garden_receipts.append(f"- `{command.name}` ({cost}): {ids}")
        return result
