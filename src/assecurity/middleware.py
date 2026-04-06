"""AgentKit middleware for FastAPI — protects endpoints for programmatic/agent consumers."""

from __future__ import annotations

import logging
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from assecurity.identity.agentkit import verify_agentkit_request

log = logging.getLogger(__name__)

PROTECTED_PREFIXES = ("/guard/",)
FREE_TRIAL_USES = 3


class AgentKitMiddleware(BaseHTTPMiddleware):
    """Verifies AgentKit headers on protected endpoints.

    Human users (browser) skip this — they don't send the agentkit header.
    Agent consumers must provide a valid agentkit header to access the API.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        path = request.url.path
        agentkit_header = request.headers.get("agentkit")

        # No agentkit header → regular user, pass through
        if not agentkit_header:
            return await call_next(request)

        # Has agentkit header → agent consumer, verify
        is_protected = any(path.startswith(p) for p in PROTECTED_PREFIXES)
        if not is_protected:
            return await call_next(request)

        resource_uri = str(request.url)
        result = await verify_agentkit_request(
            header_value=agentkit_header,
            resource_uri=resource_uri,
            endpoint=path,
            free_trial_uses=FREE_TRIAL_USES,
        )

        if not result.get("allowed"):
            from fastapi.responses import JSONResponse

            return JSONResponse(
                status_code=403,
                content={
                    "error": "agentkit_verification_failed",
                    "detail": result.get("error", "Unknown error"),
                },
            )

        # Attach agent info to request state for downstream use
        request.state.agentkit_human_id = result.get("human_id")
        request.state.agentkit_address = result.get("address")
        request.state.agentkit_usage = result.get("usage")

        return await call_next(request)
