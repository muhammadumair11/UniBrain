"""Approving proposals: applying the exact reviewed change, alone or in selected groups.

Approval coordinates several domains (task status, authority and configuration checks, client
settings, onboarding), so it lives above them. Creating, listing, rejecting and withdrawing
proposals stay in ``brain.write.queue``.
"""

from brain.orchestration.approval.decide import _clear_assent as _clear_assent
from brain.orchestration.approval.decide import approve as approve
from brain.orchestration.approval.decide import confirm_chat as confirm_chat
from brain.orchestration.approval.groups import approve_groups as approve_groups
from brain.orchestration.approval.sync import sync as sync
