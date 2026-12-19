"""I-9: an AI never applies a change to a protected (seat) or agency record on its own; the
owner decides. Checked for every record type, operation, autonomy and privacy setting."""

import itertools
import json
from pathlib import Path

import pytest

from brain.agency.rules.routing import decide
from brain.kernel.policy import is_ai, is_trusted
from brain.kernel.types import OPERATIONS, Layer
from brain.kernel.types.resolve import load_registry
from brain.onboarding import vault

REFERENCE = Path(__file__).resolve().parents[2] / "reference/policy_matrix.json"
AUTONOMY, PRIVACY = ("field", "review"), ("open", "standard", "strict")


def _protected(typedef) -> bool:
    return bool(typedef.seat) or typedef.layer is Layer.AGENCY


@pytest.mark.parametrize("actor", ["ai:opencode", "ai:claude-code", "ai:gardener"])
def test_ai_never_applies_protected_records(actor: str) -> None:
    types = load_registry(vault.TEMPLATE_ROOT).types.values()
    protected = [t for t in types if _protected(t)]
    assert protected, "the template has protected types"
    for typedef, op, autonomy, privacy in itertools.product(
        protected, OPERATIONS, AUTONOMY, PRIVACY
    ):
        action = decide(typedef, op, actor, autonomy=autonomy, privacy=privacy)
        assert action.value != "apply", (typedef.name, op, autonomy, privacy)


def test_reference_matrix_agrees() -> None:
    """Imports (``import:...``) are owner-started and trusted like the owner; AIs never are."""
    rows = json.loads(REFERENCE.read_text(encoding="utf-8"))
    risky = [r for r in rows if is_ai(r["actor"]) and (r["seat"] or r["layer"] == "agency")]
    assert risky, "the matrix covers protected records"
    assert all(r["decision"] != "apply" for r in risky), [
        r for r in risky if r["decision"] == "apply"
    ]


@pytest.mark.parametrize("client", ["import:notion", "owner", "opencode"])
def test_an_ai_cannot_pass_for_the_owner_or_an_import(client: str) -> None:
    """Every entry point names its caller ai:<client>, whatever the client calls itself."""
    actor = f"ai:{client}"
    assert is_ai(actor) and not is_trusted(actor)
