"""Deterministic block engine. Pure Python with `Decimal`, no I/O.

The engine is the only place that computes blocks (docs/03-architecture.md).
"""

RULES_VERSION = "blocks-v1"
"""Version of the per-block difference and baseline rules stored with every result."""
