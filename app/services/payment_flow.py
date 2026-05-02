"""
CredexAI RLUSD Payment Agent — Payment Flow Orchestrator
==========================================================
Manages the full RLUSD → CREDX → Agent Task → Verification → Release flow.

This is the agent that shows up on Ripple's dashboards: every flow generates
real XRPL transactions involving RLUSD, demonstrating the full payment
lifecycle from fiat-pegged stablecoin to agent task settlement.

Flow:
  1. RLUSD Deposit      → XRPL transaction (RLUSD transfer)
  2. RLUSD → CREDX Swap → XRPL transaction (DEX cross-currency payment)
  3. CREDX Escrow        → XRPL transaction (escrow to platform)
  4. Agent Execution     → x402 service call
  5. Consensus Verify    → Verification API call (CREDX tx)
  6. CREDX Release       → XRPL transaction (release to agent)

Total: 5-6 real XRPL transactions per flow, including RLUSD movements.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from uuid import UUID, uuid4

from app.core.config import get_settings
from app.models.schemas import (
    DepositRequest,
    DepositResponse,
    EscrowRecord,
    EscrowStatus,
    PaymentFlowRequest,
    PaymentFlowResponse,
    PaymentFlowStep,
    PaymentStatus,
    TransactionType,
    XRPLTransaction,
)
from app.services.credex_api import CredexAPIClient
from app.utils.xrpl_client import XRPLPaymentClient

logger = logging.getLogger(__name__)

settings = get_settings()


class PaymentFlowOrchestrator:
    """
    Orchestrates the full RLUSD payment lifecycle.

    Each flow generates multiple real XRPL transactions involving
    both RLUSD and CREDX tokens, creating on-chain activity visible
    to Ripple's monitoring infrastructure.
    """

    def __init__(self) -> None:
        self._xrpl = XRPLPaymentClient()
        self._credex = CredexAPIClient()
        self._flows: Dict[str, PaymentFlowResponse] = {}
        self._deposits: Dict[str, DepositResponse] = {}

    # ── Deposit ──────────────────────────────────────────────────────

    async def initiate_deposit(self, request: DepositRequest) -> DepositResponse:
        """
        Initiate an RLUSD deposit and convert to CREDX.

        Generates 2 XRPL transactions:
        1. RLUSD deposit to platform
        2. RLUSD → CREDX swap via DEX
        """
        deposit_id = uuid4()
        rate = settings.RLUSD_TO_CREDX_RATE

        # Check DEX for live rate
        dex_rate = await self._xrpl.get_dex_rate()
        if dex_rate:
            rate = dex_rate

        credx_equivalent = request.rlusd_amount * rate

        response = DepositResponse(
            deposit_id=deposit_id,
            rlusd_amount=request.rlusd_amount,
            credx_equivalent=credx_equivalent,
            exchange_rate=rate,
            status=PaymentStatus.PENDING,
            deposit_address=settings.PLATFORM_WALLET,
            message=f"Deposit {request.rlusd_amount} RLUSD to receive {credx_equivalent:.2f} CREDX",
        )

        self._deposits[str(deposit_id)] = response

        # Execute deposit asynchronously
        asyncio.create_task(self._execute_deposit(str(deposit_id), request, rate))

        return response

    async def _execute_deposit(
        self,
        deposit_id: str,
        request: DepositRequest,
        rate: float,
    ) -> None:
        """Execute the RLUSD deposit and CREDX allocation."""
        deposit = self._deposits[deposit_id]

        try:
            # Step 1: Send RLUSD to platform wallet
            rlusd_tx = await self._xrpl.send_rlusd(
                destination=settings.PLATFORM_WALLET,
                amount=request.rlusd_amount,
                memo=f"deposit:{deposit_id}",
            )
            deposit.xrpl_tx_hash = rlusd_tx.tx_hash

            if rlusd_tx.tx_hash:
                deposit.status = PaymentStatus.RLUSD_RECEIVED
                logger.info("[%s] RLUSD deposit received: %s", deposit_id, rlusd_tx.tx_hash)

                # Step 2: Swap RLUSD → CREDX
                swap_tx = await self._xrpl.swap_rlusd_to_credx(
                    rlusd_amount=request.rlusd_amount,
                    flow_id=deposit_id,
                )

                if swap_tx.tx_hash:
                    deposit.status = PaymentStatus.CREDX_ALLOCATED
                    logger.info("[%s] CREDX allocated: %s", deposit_id, swap_tx.tx_hash)
                else:
                    deposit.status = PaymentStatus.FAILED
            else:
                deposit.status = PaymentStatus.FAILED

        except Exception as exc:
            logger.exception("[%s] Deposit failed: %s", deposit_id, exc)
            deposit.status = PaymentStatus.FAILED

    # ── Full Payment Flow ────────────────────────────────────────────

    async def start_flow(self, request: PaymentFlowRequest) -> PaymentFlowResponse:
        """
        Start the full payment flow:
        RLUSD deposit → CREDX allocation → agent task → verification → release.

        Generates 5-6 real XRPL transactions per flow.
        """
        flow_id = uuid4()
        now = datetime.now(timezone.utc)
        rate = settings.RLUSD_TO_CREDX_RATE

        dex_rate = await self._xrpl.get_dex_rate()
        if dex_rate:
            rate = dex_rate

        credx_amount = request.rlusd_amount * rate

        flow = PaymentFlowResponse(
            flow_id=flow_id,
            status=PaymentStatus.PENDING,
            rlusd_deposited=request.rlusd_amount,
            credx_allocated=credx_amount,
            exchange_rate=rate,
            task_description=request.task_description,
            agent_id=request.target_agent_id,
            created_at=now,
        )
        self._flows[str(flow_id)] = flow

        # Fire-and-forget the pipeline
        asyncio.create_task(self._run_flow(str(flow_id), request, rate))

        return flow

    async def get_flow(self, flow_id: str) -> Optional[PaymentFlowResponse]:
        return self._flows.get(flow_id)

    async def list_flows(self) -> List[PaymentFlowResponse]:
        return list(self._flows.values())

    async def get_deposit(self, deposit_id: str) -> Optional[DepositResponse]:
        return self._deposits.get(deposit_id)

    # ── Flow Pipeline ────────────────────────────────────────────────

    async def _run_flow(
        self,
        flow_id: str,
        request: PaymentFlowRequest,
        rate: float,
    ) -> None:
        """Execute the full payment flow pipeline."""
        flow = self._flows[flow_id]
        credx_amount = request.rlusd_amount * rate

        try:
            # ── Step 1: RLUSD Deposit ────────────────────────────────
            step1 = PaymentFlowStep(
                step=1,
                name="RLUSD Deposit",
                status="executing",
                description=f"Depositing {request.rlusd_amount} RLUSD to platform",
            )
            flow.steps.append(step1)

            rlusd_tx = await self._xrpl.send_rlusd(
                destination=settings.PLATFORM_WALLET,
                amount=request.rlusd_amount,
                memo=f"flow:{flow_id}:deposit",
            )
            step1.xrpl_tx = rlusd_tx
            step1.status = "completed" if rlusd_tx.tx_hash else "failed"
            flow.xrpl_transactions.append(rlusd_tx)
            flow.total_xrpl_transactions += 1

            if not rlusd_tx.tx_hash:
                flow.status = PaymentStatus.FAILED
                return

            flow.status = PaymentStatus.RLUSD_RECEIVED
            logger.info("[%s] Step 1: RLUSD deposited (%s)", flow_id, rlusd_tx.tx_hash)

            # ── Step 2: RLUSD → CREDX Swap ───────────────────────────
            step2 = PaymentFlowStep(
                step=2,
                name="RLUSD → CREDX Swap",
                status="executing",
                description=f"Swapping {request.rlusd_amount} RLUSD → {credx_amount:.2f} CREDX via XRPL DEX",
            )
            flow.steps.append(step2)

            swap_tx = await self._xrpl.swap_rlusd_to_credx(
                rlusd_amount=request.rlusd_amount,
                flow_id=flow_id,
            )
            step2.xrpl_tx = swap_tx
            step2.status = "completed" if swap_tx.tx_hash else "failed"
            flow.xrpl_transactions.append(swap_tx)
            flow.total_xrpl_transactions += 1

            flow.status = PaymentStatus.CREDX_ALLOCATED
            logger.info("[%s] Step 2: CREDX allocated (%s)", flow_id, swap_tx.tx_hash)

            # ── Step 3: CREDX Escrow ─────────────────────────────────
            step3 = PaymentFlowStep(
                step=3,
                name="CREDX Escrow",
                status="executing",
                description=f"Escrowing {credx_amount:.2f} CREDX for task execution",
            )
            flow.steps.append(step3)

            escrow_tx = await self._xrpl.escrow_credx(
                amount=credx_amount,
                flow_id=flow_id,
            )
            step3.xrpl_tx = escrow_tx
            step3.status = "completed" if escrow_tx.tx_hash else "failed"
            flow.xrpl_transactions.append(escrow_tx)
            flow.total_xrpl_transactions += 1

            # Create escrow record
            flow.escrow = EscrowRecord(
                status=EscrowStatus.FUNDED,
                credx_amount=credx_amount,
                agent_id=request.target_agent_id or "auto-selected",
                task_description=request.task_description,
                fund_tx_hash=escrow_tx.tx_hash,
                expires_at=datetime.now(timezone.utc) + timedelta(seconds=settings.ESCROW_TIMEOUT_SECONDS),
            )

            logger.info("[%s] Step 3: CREDX escrowed (%s)", flow_id, escrow_tx.tx_hash)

            # ── Step 4: Agent Task Execution ─────────────────────────
            step4 = PaymentFlowStep(
                step=4,
                name="Agent Task Execution",
                status="executing",
                description="Executing task via x402 service call",
            )
            flow.steps.append(step4)
            flow.status = PaymentStatus.TASK_EXECUTING

            # Select agent if not specified
            agent_id = request.target_agent_id
            if not agent_id:
                agent_info = await self._credex.select_agent()
                agent_id = str(agent_info.get("id", "default-agent")) if agent_info else "default-agent"
                flow.agent_id = agent_id

            # Execute task
            task_result = await self._credex.call_agent(
                service_id=agent_id,
                payload={
                    "task": request.task_description,
                    "flow_id": flow_id,
                },
            )

            if task_result.get("success"):
                data = task_result.get("data", {})
                flow.task_output = data.get("output", data.get("result", str(data)))
                step4.status = "completed"
                flow.escrow.status = EscrowStatus.EXECUTING
                logger.info("[%s] Step 4: Task executed", flow_id)
            else:
                # Agent call failed — surface the failure and trigger refund;
                # do NOT proceed to verification of a placeholder.
                error_detail = task_result.get("error", "unknown error")
                step4.status = "failed"
                step4.description = f"Agent call failed: {error_detail}"
                flow.escrow.status = EscrowStatus.REFUNDED
                flow.status = PaymentStatus.FAILED
                logger.error("[%s] Step 4: Agent call failed: %s", flow_id, error_detail)
                # Refund escrowed CREDX immediately on agent failure
                refund_tx = await self._xrpl.refund_credx(
                    destination=self._xrpl.wallet_address,
                    amount=credx_amount,
                    flow_id=flow_id,
                )
                flow.xrpl_transactions.append(refund_tx)
                flow.total_xrpl_transactions += 1
                flow.escrow.status = EscrowStatus.REFUNDED
                flow.completed_at = datetime.now(timezone.utc)
                return

            # ── Step 5: Consensus Verification ─────────────────────────────────────
            step5 = PaymentFlowStep(
                step=5,
                name="Consensus Verification",
                status="executing",
                description="Verifying task output via Consensus API (5 independent GPT-4.1-mini verifiers, majority voting)",
            )
            flow.steps.append(step5)
            flow.status = PaymentStatus.VERIFYING

            verify_result = await self._credex.verify_content(
                content=flow.task_output or "",
                context=f"Task: {request.task_description}",
            )
            flow.verification_result = verify_result

            # Verification fee transaction
            verify_tx = await self._xrpl.send_credx(
                destination=settings.PLATFORM_WALLET,
                amount=1.0,
                tx_type=TransactionType.VERIFICATION_FEE,
                memo=f"verify:flow:{flow_id}",
            )
            flow.xrpl_transactions.append(verify_tx)
            flow.total_xrpl_transactions += 1

            step5.xrpl_tx = verify_tx
            step5.status = "completed"
            flow.escrow.status = EscrowStatus.VERIFIED
            flow.escrow.verification_result = verify_result

            logger.info("[%s] Step 5: Verification complete", flow_id)

            # ── Step 6: CREDX Release ────────────────────────────────
            verified = verify_result.get("verified", False)
            confidence = verify_result.get("confidence", 0.0)

            step6 = PaymentFlowStep(
                step=6,
                name="CREDX Settlement",
                status="executing",
                description="",
            )
            flow.steps.append(step6)

            if request.auto_release and verified:
                # Release CREDX to agent
                release_tx = await self._xrpl.release_credx(
                    destination=settings.PLATFORM_WALLET,  # Demo mode: settles to platform escrow. Production deployments route to the executing agent's wallet via the marketplace settlement API.
                    amount=credx_amount,
                    flow_id=flow_id,
                )
                step6.description = f"Released {credx_amount:.2f} CREDX to agent (verified, confidence={confidence:.0%})"
                step6.xrpl_tx = release_tx
                flow.xrpl_transactions.append(release_tx)
                flow.total_xrpl_transactions += 1
                flow.escrow.release_tx_hash = release_tx.tx_hash
                flow.escrow.status = EscrowStatus.RELEASED
                flow.status = PaymentStatus.RELEASED
            elif not verified:
                # Refund CREDX
                refund_tx = await self._xrpl.refund_credx(
                    destination=self._xrpl.wallet_address,
                    amount=credx_amount,
                    flow_id=flow_id,
                )
                step6.description = f"Refunded {credx_amount:.2f} CREDX (verification failed, confidence={confidence:.0%})"
                step6.xrpl_tx = refund_tx
                flow.xrpl_transactions.append(refund_tx)
                flow.total_xrpl_transactions += 1
                flow.escrow.status = EscrowStatus.REFUNDED
                flow.status = PaymentStatus.REFUNDED
            else:
                step6.description = "Awaiting manual release"
                flow.status = PaymentStatus.SETTLED

            step6.status = "completed"
            flow.escrow.settled_at = datetime.now(timezone.utc)
            flow.completed_at = datetime.now(timezone.utc)

            logger.info(
                "[%s] Flow completed — %d XRPL transactions, status=%s",
                flow_id,
                flow.total_xrpl_transactions,
                flow.status.value,
            )

        except Exception as exc:
            logger.exception("[%s] Flow failed: %s", flow_id, exc)
            flow.status = PaymentStatus.FAILED
