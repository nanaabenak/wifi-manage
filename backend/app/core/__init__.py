"""Core package.

Canonical settings live in ``app.core.config``. Prefer::

    from app.core.config import settings

The re-export below exists only so ``from app.core import settings`` keeps working;
do not add a second Settings class here.
"""

from __future__ import annotations

from app.core.config import Settings, settings

__all__ = ["Settings", "settings"]
