"""Moved to app/core/register.py (decision D2: what both verticals share lives in app/core). This name stays as an alias of the same module,
so existing imports and their registries are one and the same."""
import sys

from app.core import register as _moved

sys.modules[__name__] = _moved
