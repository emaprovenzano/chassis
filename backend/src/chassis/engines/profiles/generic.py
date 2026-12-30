"""Any ACP agent chassis has no special knowledge of."""

from __future__ import annotations

from .base import HarnessProfile


class GenericProfile(HarnessProfile):
    refuses_repo_config = True
