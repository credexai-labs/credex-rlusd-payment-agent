"""
CredexAI RLUSD Payment Agent — Schemas
========================================
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


# ── Enums ────────────────────────────────────────────────────────────

class PaymentStatus(str, Enum):
    PENDING = "pending"
    RLUSD_RECEIVED = "rlusd_received"
    CREDX_ALLOCATED = "credx_allocated"
    TASK_EXECUTING = "task_executing"
    VERIFYING = "verifying"
    SETTLED = "settled"
    RELEASED = "released"
    REFUNDED = "refunded"
    FAILED = "failed"


class EscrowStatus(str, Enum):
    CREATED = "created"
    FUNDED = "funded"
    EXECUTING = "executing"
    VERIFIED = "verified"
    RELEASED = "released"
    REFUNDED = "refunded"
    EXPIRED = "expired"


class TransactionType(str, Enum):
    RLUSD_DEPOSIT = "rlusd_deposit"
    RLUSD_TO_CREDX_SWAP = "rlusd_to_credx_swap"
    CREDX_ESCROW = "credx_escrow"
    CREDX_RELEASE = "credx_release"
    CREDX_REFUND = "credx_refund"
    VERIFICATION_FEE = "verification_fee"
    AGENT_PAYMENT = "agent_payment"


# ── Requests ─────────────────────────────────────────────────────────

class DepositRequest(BaseModel):
    """Initiate an RLUSD deposit for CREDX allocation."""
    rlusd_amount: float = Field(..., ge=0.10, le=10000.0, description="RLUSD amount to deposit")
    purpose: str = Field(default="agent_credits", description="Purpose of the deposit")
    callback_url: Optional[str] = None


class PaymentFlowRequest(BaseModel):
    """
    Full payment flow: RLUSD deposit → CREDX allocation → agent task → verification → release.
    """
    rlusd_amount: float = Field(..., ge=0.10, le=10000.0, description="RLUSD to deposit")
    task_description: str = Field(..., min_length=10, max_length=5000, description="Agent task to execute")
    target_agent_id: Optional[str] = Field(default=None, description="Specific agent to hire (or auto-select)")
    auto_release: bool = Field(default=True, description="Auto-release CREDX on successful verification")


class EscrowCreateRequest(BaseModel):
    """Create a CREDX escrow for an agent task."""
    credx_amount: float = Field(..., ge=1.0, description="CREDX to escrow")
    agent_id: str = Field(..., description="Target agent ID")
    task_description: str = Field(..., min_length=10)
    timeout_seconds: int = Field(default=3600, ge=60, le=86400)


class EscrowReleaseRequest(BaseModel):
    """Release or refund an escrow."""
    escrow_id: str
    action: str = Field(default="release", pattern="^(release|refund)$")
    reason: Optional[str] = None


# ── Sub-models ───────────────────────────────────────────────────────

class XRPLTransaction(BaseModel):
    """Record of a single XRPL transaction."""
    tx_hash: str
    tx_type: TransactionType
    amount: float
    currency: str
    source: str
    destination: str
    status: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    memo: str = ""
    ledger_index: Optional[int] = None


class EscrowRecord(BaseModel):
    """CREDX escrow record."""
    escrow_id: UUID = Field(default_factory=uuid4)
    status: EscrowStatus = EscrowStatus.CREATED
    credx_amount: float
    agent_id: str
    task_description: str
    fund_tx_hash: Optional[str] = None
    release_tx_hash: Optional[str] = None
    verification_result: Optional[Dict[str, Any]] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: Optional[datetime] = None
    settled_at: Optional[datetime] = None


class PaymentFlowStep(BaseModel):
    """A single step in the payment flow."""
    step: int
    name: str
    status: str
    description: str
    xrpl_tx: Optional[XRPLTransaction] = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


# ── Responses ────────────────────────────────────────────────────────

class DepositResponse(BaseModel):
    """Response after initiating an RLUSD deposit."""
    deposit_id: UUID = Field(default_factory=uuid4)
    rlusd_amount: float
    credx_equivalent: float
    exchange_rate: float
    status: PaymentStatus = PaymentStatus.PENDING
    deposit_address: str = ""
    xrpl_tx_hash: Optional[str] = None
    message: str = ""


class PaymentFlowResponse(BaseModel):
    """Full payment flow status."""
    flow_id: UUID = Field(default_factory=uuid4)
    status: PaymentStatus = PaymentStatus.PENDING
    rlusd_deposited: float = 0.0
    credx_allocated: float = 0.0
    exchange_rate: float = 0.0
    task_description: str = ""
    agent_id: Optional[str] = None

    # Flow steps
    steps: List[PaymentFlowStep] = Field(default_factory=list)

    # XRPL transactions
    xrpl_transactions: List[XRPLTransaction] = Field(default_factory=list)
    total_xrpl_transactions: int = 0

    # Escrow
    escrow: Optional[EscrowRecord] = None

    # Verification
    verification_result: Optional[Dict[str, Any]] = None

    # Output
    task_output: Optional[str] = None

    # Timestamps
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    completed_at: Optional[datetime] = None


class EscrowResponse(BaseModel):
    """Escrow operation response."""
    escrow: EscrowRecord
    xrpl_tx: Optional[XRPLTransaction] = None
    message: str = ""


class BalanceResponse(BaseModel):
    """Wallet balance information."""
    address: str
    xrp_balance: float = 0.0
    rlusd_balance: float = 0.0
    credx_balance: float = 0.0
    rlusd_issuer: str = ""
    credx_issuer: str = ""


class ExchangeRateResponse(BaseModel):
    """Current RLUSD/CREDX exchange rate."""
    rlusd_to_credx: float
    credx_to_rlusd: float
    source: str = "configured"
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class HealthResponse(BaseModel):
    service: str = "credexai-rlusd-payment-agent"
    version: str = "1.0.0"
    status: str = "healthy"
    xrpl_connected: bool = False
    credex_api_reachable: bool = False
    wallet_address: str = ""
