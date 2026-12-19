"""The AI-driven setup: steps that probe the machine, plan a change, apply it and verify it.

Part 1 of the rebuild (P6) reads only: ``flow.status`` reports every step. Machine facts reach
the steps through ``env.Env``, never directly, so checks run against a temporary home.
"""
