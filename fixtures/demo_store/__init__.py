"""Deterministic demo store. Each fault is one switch away from the repaired twin."""

from .server import FAULTS, DemoStore

__all__ = ["FAULTS", "DemoStore"]
