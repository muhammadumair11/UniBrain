"""Delegation levels per area and operation: 1 informs, 2 recommends, 3-4 ask, 5-6 apply.

A role's own delegation caps can only lower the configured level, never raise it.
"""

from brain.agency import policy
from brain.agency.rules.base import CallRule
from brain.agency.rules.context import Call
from brain.kernel.policy import Decision

INSTRUCTIONS = {1: "can only inform", 2: "can recommend changes in chat"}


class DelegationLevel(CallRule):
    name = "delegation-level"
    order = 180
    summary = (
        "The lowest delegation level across the touched areas decides: 1 informs, 2 recommends "
        "in chat, 3 and 4 ask in chat, 5 and 6 apply."
    )

    def level(self, call: Call) -> int | None:
        _, levels = policy.delegation(call.root)
        areas = call.areas or {"*"}
        found = [
            level
            for area in areas
            if (level := policy.level_for(levels, area, call.operation)) is not None
        ]
        if "delegation_level" in call.role_config:
            for area in areas:
                cap = policy.level_for(call.role_config["delegation"], area, call.operation)
                found.append(cap if cap is not None else call.role_config["delegation_level"])
        return min(found) if found else None

    def evaluate(self, call: Call) -> Decision | None:
        if not call.ai:
            return None
        level = self.level(call)
        if level is None:
            return None
        if level <= 2:
            return self.refuse(f"Delegation level {level} {INSTRUCTIONS[level]}.")
        if level in {3, 4}:
            return self.review(f"Delegation level {level} asks in chat.", level)
        return self.apply(f"Delegation level {level} applies.", level)
