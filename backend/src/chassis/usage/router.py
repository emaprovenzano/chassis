"""``/api/usage``."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from .service import UsageService


def create_usage_router(service: UsageService) -> APIRouter:
    """Build the ``/api/usage`` router bound to *service*."""
    router = APIRouter()

    @router.get("/api/usage")
    def get_usage() -> dict[str, Any]:
        return service.usage()

    return router
