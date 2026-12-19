"""Processes that coordinate several domain packages: tasks, chat actions, approvals, sharing.

This is the top of the shared domain layer (plan/05, D17). Lower packages never import it; it
runs nested commands through ``session.dispatch`` instead of importing the command bus. Import
the module you need; this package file stays empty so importing one never loads the rest.
"""
