"""`context`: the notes an AI should see for a question, each with the reason it was chosen.

How a bundle is made:

1. **Purpose first.** Every call states what the context is for. Notes whose ``use_limits``
   say ``not_for`` that purpose are left out entirely: not shown, not walked through, only
   counted. Withheld records can appear as direct title matches, never as graph hops.
2. **Seeds.** Named notes and the strongest keyword and meaning matches for the question.
3. **Walk.** Personalised PageRank from the seeds over the notes within ``max_hops`` links,
   including bounded meaning links, weighted by the rulebook. Activation from several
   seeds adds up; every hop weakens it.
4. **Recency.** Recently updated notes get a small, power-law lift.
5. **Bundle.** Notes best first, while each is worth at least ``min_share`` of the best and the
   token budget lasts. Each carries the strongest path from a seed (``why``) and, if the
   session may see it (the same visibility rule as `read`), the start of its text. Notes that
   didn't fit are listed by title under ``more``, so the AI can `read` them.

The same question on the same vault and rulebook always gives the same bundle: every
loop runs in a fixed order, scores are rounded, and ties are broken by path. The engine calls
no AI; the AI writes any summary itself.

``models`` holds the bundle types, ``graph`` the walk, ``scoring`` recency and excerpts,
``steps`` the seeds, goals and items, and ``bundle`` the ``context`` command itself.
"""

from brain.read.context.bundle import context as context
from brain.read.context.models import ContextBundle as ContextBundle
from brain.read.context.models import ContextItem as ContextItem
from brain.read.context.models import GoalContext as GoalContext
from brain.read.context.models import GoalEvidence as GoalEvidence
from brain.read.context.models import Step as Step
