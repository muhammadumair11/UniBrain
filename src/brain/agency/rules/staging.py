"""Draft and paused sessions turn every AI write into a chat proposal."""

from brain.agency.rules.base import Rule
from brain.kernel.context import RequestContext
from brain.kernel.policy import Decision, is_ai


class DraftOrPausedForcesReview(Rule):
    name = "draft-or-paused"
    order = 190
    summary = "While a session is drafting or paused, every AI write waits for a chat decision."

    def evaluate(self, by: str, context: RequestContext) -> Decision | None:
        if is_ai(by) and (context.draft or context.paused):
            return self.review()
        return None
