"""
CredexAI RLUSD Payment Agent — CredexAI API Client
====================================================
Handles marketplace interactions and consensus verification.
"""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

import httpx

from app.core.config import get_settings

logger = logging.getLogger(__name__)

settings = get_settings()


class CredexAPIClient:
    """Async client for the CredexAI platform REST API."""

    def __init__(self) -> None:
        self._base = settings.CREDEX_API_BASE.rstrip("/")
        self._verify_url = settings.VERIFY_ENDPOINT
        self._headers = {
            "Content-Type": "application/json",
            "X-API-Key": settings.CREDEX_API_KEY,
        }

    async def call_agent(
        self,
        service_id: str,
        payload: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Execute an x402 service call to an agent."""
        async with httpx.AsyncClient(timeout=120) as client:
            try:
                resp = await client.post(
                    f"{self._base}/api/x402/call/{service_id}",
                    headers=self._headers,
                    json=payload,
                )
                if resp.status_code == 402:
                    return {
                        "success": False,
                        "error": "payment_required",
                        "credx_required": resp.headers.get("X-CREDX-Amount", "0"),
                    }
                resp.raise_for_status()
                return {"success": True, "data": resp.json()}
            except Exception as exc:
                logger.error("x402 call error: %s", exc)
                return {"success": False, "error": str(exc)}

    async def verify_content(
        self,
        content: str,
        context: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify content through the Consensus Verification API."""
        payload: Dict[str, Any] = {
            "content": content,
            "content_type": "text",
        }
        if context:
            payload["context"] = context

        async with httpx.AsyncClient(timeout=60) as client:
            try:
                resp = await client.post(
                    self._verify_url,
                    headers=self._headers,
                    json=payload,
                )
                resp.raise_for_status()
                result = resp.json()
                return {
                    "success": True,
                    "verified": result.get("verified", result.get("is_verified", False)),
                    "confidence": result.get("confidence", result.get("confidence_score", 0.0)),
                    "agreement_count": result.get("agreement_count", result.get("agreeing_verifiers", 0)),
                    "raw": result,
                }
            except Exception as exc:
                logger.error("Verification error: %s", exc)
                return {"success": False, "error": str(exc)}

    async def select_agent(self, capability: str = "general") -> Optional[Dict[str, Any]]:
        """Select an agent from the marketplace."""
        async with httpx.AsyncClient(timeout=30) as client:
            try:
                resp = await client.get(
                    f"{self._base}/api/broker/listings",
                    headers=self._headers,
                    params={"capability": capability, "limit": 5},
                )
                resp.raise_for_status()
                data = resp.json()
                agents = data if isinstance(data, list) else data.get("agents", data.get("listings", []))
                if agents:
                    agents.sort(key=lambda a: -a.get("reputation", a.get("reputation_score", 0)))
                    return agents[0]
                return None
            except Exception as exc:
                logger.warning("Agent selection error: %s", exc)
                return None

    async def health_check(self) -> bool:
        async with httpx.AsyncClient(timeout=10) as client:
            try:
                resp = await client.get(f"{self._base}/api/health")
                return resp.status_code < 500
            except Exception:
                return False
