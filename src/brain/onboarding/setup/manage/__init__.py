"""Owner operations through the AI client (plan/19, D19).

Each operation is a plan (preview plus a state digest re-checked at decision time) applied
after the owner's decision in chat, through the same packets as setup (``actions.py``).
Passwords are typed in the private window; irreversible steps also need the owner's Confirm
click there, which the AI cannot give.
"""

from brain.onboarding.setup.manage.registry import OPERATIONS as OPERATIONS
from brain.onboarding.setup.manage.registry import Applier as Applier
from brain.onboarding.setup.manage.registry import Planner as Planner
from brain.onboarding.setup.manage.registry import status as status
