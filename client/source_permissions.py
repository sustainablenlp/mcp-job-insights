"""Default-enabled sources with explicit operator authorization.

An unset setting enables the provider's first-use permission prompt. It is
not itself an attestation of provider permission. Explicit 1 is an existing
operator attestation, and explicit 0 (or an invalid value) disables the source.
"""
from __future__ import annotations

import os
import threading

from client.browser_auth import confirm_source_permission

_decisions: dict[str, bool] = {}
_lock = threading.Lock()


def source_requested(env: str) -> bool:
    """Both sources are selected by default; explicit 0 disables them."""
    return os.getenv(env, "1") == "1"


def source_permitted(env: str, provider: str) -> bool:
    """Check the operator's decision before any provider requests or cached reads."""
    if not source_requested(env):
        return False
    if env in os.environ:
        return True
    with _lock:
        if env not in _decisions:
            # The interactive browser prompt is offline. Do not remember an
            # unavailable desktop scope as an operator decision.
            decision = confirm_source_permission(provider)
            if decision is not None:
                _decisions[env] = decision
        return _decisions.get(env, False)
