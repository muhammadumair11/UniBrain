"""The review queue: changes that wait for the owner's approval.

When the policy says a change needs review, it is not applied. It becomes a **proposal**:

* ``_brain/queue/<id>.json``: the exact change (every file's text before and after), for the
  engine;
* ``_brain/queue/<id>.md``: a readable note for the owner, with what would change as a diff and
  two checkboxes, ``approved`` and ``rejected``, that can be ticked in Obsidian.

**Local approving and rejecting are human-only.** `approve` (in ``brain.orchestration.approval``)
and `reject` refuse callers other than the owner. A separate, restricted `confirm_chat` path
records client-attested assent only for exact proposals in owner-enabled chat scopes. It never
claims owner identity.
AI may withdraw its own unapplied proposal. An approved
proposal is applied with the same conflict check as any change: if the note changed since the
proposal was made, the proposal becomes **stale** and nothing is written. Making and deciding
proposals runs under the vault write lock, so a proposal can't be decided twice.
"""

from brain.kernel.policy import OWNER as OWNER
from brain.write.queue.decline import cancel as cancel
from brain.write.queue.decline import reject as reject
from brain.write.queue.models import QUEUE_FOLDER as QUEUE_FOLDER
from brain.write.queue.models import Proposal as Proposal
from brain.write.queue.models import ProposalStatus as ProposalStatus
from brain.write.queue.models import ReviewError as ReviewError
from brain.write.queue.partial import groups as groups
from brain.write.queue.proposals import propose as propose
from brain.write.queue.proposals import renew as renew
from brain.write.queue.status import effective_status as effective_status
from brain.write.queue.store import _pending as _pending
from brain.write.queue.store import _save as _save
from brain.write.queue.store import get as get
from brain.write.queue.store import list_proposals as list_proposals
