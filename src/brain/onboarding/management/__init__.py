"""Shared local lifecycle operations: reset, clean-up, recovery and backups.

No interface owns a second implementation. Plans are previewed first; ``run.execute`` applies
one with a journal so an interruption can be recovered.
"""

# Modules the lifecycle code writes with, so checks can replace them in one place.
from brain.kernel.io import fileio as fileio
from brain.onboarding.management.backups import backup_registry as backup_registry
from brain.onboarding.management.backups import backups as backups
from brain.onboarding.management.backups import create_backup as create_backup
from brain.onboarding.management.cleanup import attachment_plan as attachment_plan
from brain.onboarding.management.cleanup import record_plan as record_plan
from brain.onboarding.management.cleanup import records_plan as records_plan
from brain.onboarding.management.core import SCOPES as SCOPES
from brain.onboarding.management.core import Plan as Plan
from brain.onboarding.management.core import _ephemeral as _ephemeral
from brain.onboarding.management.core import _read as _read
from brain.onboarding.management.core import journal_path as journal_path
from brain.onboarding.management.core import require_owner as require_owner
from brain.onboarding.management.core import state as state
from brain.onboarding.management.reset import plan as plan
from brain.onboarding.management.run import execute as execute
from brain.onboarding.management.run import recover as recover
from brain.onboarding.management.run import stop_service as stop_service
from brain.secrets import terminal as terminal
