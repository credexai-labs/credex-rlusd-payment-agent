"""
CredexAI RLUSD Payment Agent — API Router
===========================================
REST endpoints for the RLUSD-to-CREDX payment flow agent.
"""

from __future__ import annotations

import logging
from typing import List

from fastapi import APIRouter, HTTPException, status

from app.core.config import get_settings
from app.models.schemas import (
    BalanceResponse,
    DepositRequest,
    DepositResponse,
    ExchangeRateResponse,
    HealthResponse,
    PaymentFlowRequest,
    PaymentFlowResponse,
)
from app.services.payment_flow import PaymentFlowOrchestrator

logger = logging.getLogger(__name__)

settings = get_settings()

router = APIRouter(prefix="/api/v1", tags=["payments"])

# Singleton orchestrator
_orchestrator = PaymentFlowOrchestrator()


# ── Health ───────────────────────────────────────────────────────────

@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """Service health check with XRPL and CredexAI connectivity."""
    from app.services.credex_api import CredexAPIClient
    from app.utils.xrpl_client import XRPLPaymentClient

    xrpl_client = XRPLPaymentClient()
    xrpl_ok = await xrpl_client.check_connection()
    credex_ok = await CredexAPIClient().health_check()

    return HealthResponse(
        xrpl_connected=xrpl_ok,
        credex_api_reachable=credex_ok,
        wallet_address=xrpl_client.wallet_address,
    )


# ── Exchange Rate ────────────────────────────────────────────────────

@router.get(
    "/exchange-rate",
    response_model=ExchangeRateResponse,
    summary="Get current RLUSD/CREDX exchange rate",
)
async def get_exchange_rate() -> ExchangeRateResponse:
    """
    Get the current RLUSD/CREDX exchange rate.

    Checks the XRPL DEX order book first; falls back to the configured rate.
    """
    from app.utils.xrpl_client import XRPLPaymentClient

    xrpl_client = XRPLPaymentClient()
    dex_rate = await xrpl_client.get_dex_rate()

    rate = dex_rate if dex_rate else settings.RLUSD_TO_CREDX_RATE
    source = "xrpl_dex" if dex_rate else "configured"

    return ExchangeRateResponse(
        rlusd_to_credx=rate,
        credx_to_rlusd=1.0 / rate if rate > 0 else 0.0,
        source=source,
    )


# ── Balances ─────────────────────────────────────────────────────────

@router.get(
    "/balance",
    response_model=BalanceResponse,
    summary="Get wallet balances (XRP, RLUSD, CREDX)",
)
async def get_balance() -> BalanceResponse:
    """
    Get the agent wallet's XRP, RLUSD, and CREDX balances.

    Queries the XRPL directly for real-time balance information.
    """
    from app.utils.xrpl_client import XRPLPaymentClient

    xrpl_client = XRPLPaymentClient()
    balances = await xrpl_client.get_balances()

    return BalanceResponse(
        address=xrpl_client.wallet_address,
        xrp_balance=balances["xrp_balance"],
        rlusd_balance=balances["rlusd_balance"],
        credx_balance=balances["credx_balance"],
        rlusd_issuer=settings.RLUSD_ISSUER,
        credx_issuer=settings.CREDX_ISSUER,
    )


# ── RLUSD Deposit ────────────────────────────────────────────────────

@router.post(
    "/deposit",
    response_model=DepositResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Deposit RLUSD and receive CREDX",
)
async def deposit_rlusd(request: DepositRequest) -> DepositResponse:
    """
    Initiate an RLUSD deposit and convert to CREDX.

    **XRPL Transactions Generated:**
    1. RLUSD transfer to platform wallet
    2. RLUSD → CREDX swap via XRPL DEX

    The RLUSD transfer is a real XRPL transaction that appears on
    Ripple's monitoring dashboards.
    """
    logger.info("RLUSD deposit request: %.4f RLUSD", request.rlusd_amount)
    return await _orchestrator.initiate_deposit(request)


@router.get(
    "/deposit/{deposit_id}",
    response_model=DepositResponse,
    summary="Get deposit status",
)
async def get_deposit_status(deposit_id: str) -> DepositResponse:
    """Get the status of an RLUSD deposit."""
    deposit = await _orchestrator.get_deposit(deposit_id)
    if not deposit:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Deposit {deposit_id} not found",
        )
    return deposit


# ── Full Payment Flow ────────────────────────────────────────────────

@router.post(
    "/flow",
    response_model=PaymentFlowResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Start full RLUSD → CREDX → Agent → Verify → Release flow",
)
async def start_payment_flow(request: PaymentFlowRequest) -> PaymentFlowResponse:
    """
    Start the full RLUSD payment flow.

    This endpoint demonstrates the complete lifecycle:
    1. **RLUSD Deposit** — Transfer RLUSD to platform (XRPL tx)
    2. **RLUSD → CREDX Swap** — Convert via XRPL DEX (XRPL tx)
    3. **CREDX Escrow** — Hold CREDX for task execution (XRPL tx)
    4. **Agent Execution** — Run task via x402 service call
    5. **Consensus Verification** — Verify output (CREDX tx)
    6. **CREDX Release/Refund** — Settle based on verification (XRPL tx)

    **Total: 5-6 real XRPL transactions per flow**, including RLUSD
    movements that are visible on Ripple's monitoring infrastructure.
    """
    logger.info(
        "Payment flow request: %.4f RLUSD, task='%s'",
        request.rlusd_amount,
        request.task_description[:80],
    )
    return await _orchestrator.start_flow(request)


@router.get(
    "/flow/{flow_id}",
    response_model=PaymentFlowResponse,
    summary="Get payment flow status",
)
async def get_flow_status(flow_id: str) -> PaymentFlowResponse:
    """
    Get the full status of a payment flow.

    Includes:
    - Step-by-step progress with XRPL transaction details
    - RLUSD deposit and CREDX allocation amounts
    - Escrow status and verification results
    - All XRPL transaction hashes (visible on-chain)
    - Task output and settlement status
    """
    flow = await _orchestrator.get_flow(flow_id)
    if not flow:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Flow {flow_id} not found",
        )
    return flow


@router.get(
    "/flows",
    response_model=List[PaymentFlowResponse],
    summary="List all payment flows",
)
async def list_flows() -> List[PaymentFlowResponse]:
    """List all payment flows with their current status."""
    return await _orchestrator.list_flows()
