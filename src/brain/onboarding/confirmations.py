"""Mark onboarding items confirmed once an approved configuration change settles them."""

from pathlib import Path

from brain.agency import policy
from brain.agency.configuration import PATHS
from brain.agency.safeguards import FEATURES
from brain.history.changelog import FileChange
from brain.kernel.context import Consent
from brain.onboarding.choices import save_decision


def confirm_onboarding(
    root: Path, files: list[FileChange], *, by: str = "owner", consent: Consent | None
) -> None:
    if not (root / "_brain/manifest.json").is_file():
        return
    for item in files:
        if item.path in {PATHS["dial"], PATHS["privacy"]}:
            save_decision(root, f"file:{item.path}", "confirmed", by=by, consent=consent)
        elif item.path in {PATHS["autonomy"], PATHS["delegation"]}:
            from brain.agency import presets

            if presets.current(root) is not None:
                save_decision(root, "preset:choice", "confirmed", by=by, consent=consent)
        elif item.path == PATHS["self"]:
            values = policy.settings(root, "self")
            if all(type(values.get(key)) is bool for key in FEATURES):
                save_decision(root, "self setup:choices", "confirmed", by=by, consent=consent)
