"""
CredexAI RLUSD Payment Agent — XRPL Client
============================================
Full XRPL integration for RLUSD deposits, CREDX swaps, escrow,
and settlement. Generates real XRPL transactions visible on-chain.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import xrpl
from xrpl.clients import JsonRpcClient
from xrpl.models import (
    AccountInfo,
    AccountLines,
    BookOffers,
    IssuedCurrencyAmount,
    Payment,
    XRP,
)
from xrpl.transaction import submit_and_wait
from xrpl.wallet import Wallet

from app.core.config import get_settings
from app.models.schemas import TransactionType, XRPLTransaction

logger = logging.getLogger(__name__)


class XRPLPaymentClient:
    """
    Full-featured XRPL client for the RLUSD Payment Agent.

    Handles:
    - RLUSD deposits and balance queries
    - RLUSD → CREDX swaps (via DEX or direct)
    - CREDX escrow (send to platform wallet with memo)
    - CREDX release / refund
    - Transaction history and verification
    """

    def __init__(self) -> None:
        self._settings = get_settings()
        self._rpc_url = self._settings.XRPL_JSON_RPC_URL
        self._wallet: Optional[Wallet] = None

    # ── Wallet ───────────────────────────────────────────────────────

    def _get_wallet(self) -> Wallet:
        if self._wallet is None:
            seed = self._settings.XRPL_WALLET_SEED
            if not seed:
                raise RuntimeError("XRPL_WALLET_SEED is not configured")
            self._wallet = Wallet.from_seed(seed)
            logger.info("XRPL wallet loaded: %s", self._wallet.classic_address)
        return self._wallet

    @property
    def wallet_address(self) -> str:
        try:
            return self._get_wallet().classic_address
        except Exception:
            return ""

    def _get_client(self) -> JsonRpcClient:
        return JsonRpcClient(self._rpc_url)

    # ── Connection ───────────────────────────────────────────────────

    async def check_connection(self) -> bool:
        try:
            client = self._get_client()
            xrpl.account.does_account_exist(self._settings.PLATFORM_WALLET, client)
            return True
        except Exception as exc:
            logger.warning("XRPL connection check failed: %s", exc)
            return False

    # ── Balance Queries ──────────────────────────────────────────────

    async def get_balances(self, address: Optional[str] = None) -> Dict[str, float]:
        """
        Get XRP, RLUSD, and CREDX balances for an address.

        Returns a dict with xrp_balance, rlusd_balance, credx_balance.
        """
        if address is None:
            address = self._get_wallet().classic_address

        client = self._get_client()
        balances = {"xrp_balance": 0.0, "rlusd_balance": 0.0, "credx_balance": 0.0}

        try:
            # XRP balance
            acct_info = client.request(AccountInfo(account=address))
            xrp_drops = int(acct_info.result.get("account_data", {}).get("Balance", "0"))
            balances["xrp_balance"] = xrp_drops / 1_000_000

            # Trust line balances (RLUSD, CREDX)
            lines_resp = client.request(AccountLines(account=address))
            for line in lines_resp.result.get("lines", []):
                currency = line.get("currency", "")
                issuer = line.get("account", "")
                balance = float(line.get("balance", "0"))

                if currency == self._settings.RLUSD_CURRENCY and issuer == self._settings.RLUSD_ISSUER:
                    balances["rlusd_balance"] = balance
                elif currency == self._settings.CREDX_CURRENCY and issuer == self._settings.CREDX_ISSUER:
                    balances["credx_balance"] = balance

            logger.info(
                "Balances for %s: XRP=%.2f, RLUSD=%.2f, CREDX=%.2f",
                address,
                balances["xrp_balance"],
                balances["rlusd_balance"],
                balances["credx_balance"],
            )
            return balances

        except Exception as exc:
            logger.error("Balance query failed: %s", exc)
            return balances

    # ── RLUSD Operations ─────────────────────────────────────────────

    async def send_rlusd(
        self,
        destination: str,
        amount: float,
        memo: str = "",
    ) -> XRPLTransaction:
        """Send RLUSD to a destination address."""
        wallet = self._get_wallet()
        client = self._get_client()

        payment = Payment(
            account=wallet.classic_address,
            destination=destination,
            amount=IssuedCurrencyAmount(
                currency=self._settings.RLUSD_CURRENCY,
                issuer=self._settings.RLUSD_ISSUER,
                value=str(amount),
            ),
        )

        logger.info("Submitting RLUSD payment: %.4f RLUSD → %s", amount, destination)

        try:
            response = submit_and_wait(payment, client, wallet)
            tx_hash = response.result.get("hash", "")
            status = response.result.get("meta", {}).get("TransactionResult", "unknown")
            ledger = response.result.get("ledger_index", None)

            logger.info("RLUSD payment settled: %s (%s)", tx_hash, status)

            return XRPLTransaction(
                tx_hash=tx_hash,
                tx_type=TransactionType.RLUSD_DEPOSIT,
                amount=amount,
                currency="RLUSD",
                source=wallet.classic_address,
                destination=destination,
                status=status,
                memo=memo,
                ledger_index=ledger,
            )
        except Exception as exc:
            logger.error("RLUSD payment failed: %s", exc)
            return XRPLTransaction(
                tx_hash="",
                tx_type=TransactionType.RLUSD_DEPOSIT,
                amount=amount,
                currency="RLUSD",
                source=wallet.classic_address,
                destination=destination,
                status=f"failed: {exc}",
                memo=memo,
            )

    # ── CREDX Operations ─────────────────────────────────────────────

    async def send_credx(
        self,
        destination: str,
        amount: float,
        tx_type: TransactionType = TransactionType.AGENT_PAYMENT,
        memo: str = "",
    ) -> XRPLTransaction:
        """Send CREDX tokens to a destination."""
        wallet = self._get_wallet()
        client = self._get_client()

        payment = Payment(
            account=wallet.classic_address,
            destination=destination,
            amount=IssuedCurrencyAmount(
                currency=self._settings.CREDX_CURRENCY,
                issuer=self._settings.CREDX_ISSUER,
                value=str(amount),
            ),
        )

        logger.info("Submitting CREDX payment: %.2f CREDX → %s", amount, destination)

        try:
            response = submit_and_wait(payment, client, wallet)
            tx_hash = response.result.get("hash", "")
            status = response.result.get("meta", {}).get("TransactionResult", "unknown")
            ledger = response.result.get("ledger_index", None)

            logger.info("CREDX payment settled: %s (%s)", tx_hash, status)

            return XRPLTransaction(
                tx_hash=tx_hash,
                tx_type=tx_type,
                amount=amount,
                currency="CREDX",
                source=wallet.classic_address,
                destination=destination,
                status=status,
                memo=memo,
                ledger_index=ledger,
            )
        except Exception as exc:
            logger.error("CREDX payment failed: %s", exc)
            return XRPLTransaction(
                tx_hash="",
                tx_type=tx_type,
                amount=amount,
                currency="CREDX",
                source=wallet.classic_address,
                destination=destination,
                status=f"failed: {exc}",
                memo=memo,
            )

    # ── RLUSD → CREDX Swap (via DEX or Cross-Currency Payment) ──────

    async def swap_rlusd_to_credx(
        self,
        rlusd_amount: float,
        flow_id: str,
    ) -> XRPLTransaction:
        """
        Swap RLUSD for CREDX using XRPL's built-in DEX.

        Uses a cross-currency Payment that leverages the XRPL order book
        to convert RLUSD to CREDX in a single atomic transaction.
        """
        wallet = self._get_wallet()
        client = self._get_client()

        credx_amount = rlusd_amount * self._settings.RLUSD_TO_CREDX_RATE
        slippage = self._settings.SLIPPAGE_TOLERANCE

        # Cross-currency payment: send RLUSD, deliver CREDX to self
        payment = Payment(
            account=wallet.classic_address,
            destination=wallet.classic_address,  # self-payment for swap
            amount=IssuedCurrencyAmount(
                currency=self._settings.CREDX_CURRENCY,
                issuer=self._settings.CREDX_ISSUER,
                value=str(round(credx_amount, 6)),
            ),
            send_max=IssuedCurrencyAmount(
                currency=self._settings.RLUSD_CURRENCY,
                issuer=self._settings.RLUSD_ISSUER,
                value=str(round(rlusd_amount * (1 + slippage), 6)),
            ),
        )

        logger.info(
            "Swapping %.4f RLUSD → %.2f CREDX (rate=%.2f, slippage=%.1f%%)",
            rlusd_amount,
            credx_amount,
            self._settings.RLUSD_TO_CREDX_RATE,
            slippage * 100,
        )

        try:
            response = submit_and_wait(payment, client, wallet)
            tx_hash = response.result.get("hash", "")
            status = response.result.get("meta", {}).get("TransactionResult", "unknown")
            ledger = response.result.get("ledger_index", None)

            logger.info("RLUSD→CREDX swap settled: %s (%s)", tx_hash, status)

            return XRPLTransaction(
                tx_hash=tx_hash,
                tx_type=TransactionType.RLUSD_TO_CREDX_SWAP,
                amount=rlusd_amount,
                currency="RLUSD→CREDX",
                source=wallet.classic_address,
                destination=wallet.classic_address,
                status=status,
                memo=f"swap:rlusd_to_credx:{flow_id}",
                ledger_index=ledger,
            )
        except Exception as exc:
            logger.error("RLUSD→CREDX swap failed: %s", exc)
            return XRPLTransaction(
                tx_hash="",
                tx_type=TransactionType.RLUSD_TO_CREDX_SWAP,
                amount=rlusd_amount,
                currency="RLUSD→CREDX",
                source=wallet.classic_address,
                destination=wallet.classic_address,
                status=f"failed: {exc}",
                memo=f"swap:rlusd_to_credx:{flow_id}",
            )

    # ── Escrow Operations ────────────────────────────────────────────

    async def escrow_credx(
        self,
        amount: float,
        flow_id: str,
    ) -> XRPLTransaction:
        """Escrow CREDX to the platform wallet for task execution."""
        return await self.send_credx(
            destination=self._settings.PLATFORM_WALLET,
            amount=amount,
            tx_type=TransactionType.CREDX_ESCROW,
            memo=f"escrow:payment_flow:{flow_id}",
        )

    async def release_credx(
        self,
        destination: str,
        amount: float,
        flow_id: str,
    ) -> XRPLTransaction:
        """Release escrowed CREDX to the executing agent."""
        return await self.send_credx(
            destination=destination,
            amount=amount,
            tx_type=TransactionType.CREDX_RELEASE,
            memo=f"release:payment_flow:{flow_id}",
        )

    async def refund_credx(
        self,
        destination: str,
        amount: float,
        flow_id: str,
    ) -> XRPLTransaction:
        """Refund escrowed CREDX back to the depositor."""
        return await self.send_credx(
            destination=destination,
            amount=amount,
            tx_type=TransactionType.CREDX_REFUND,
            memo=f"refund:payment_flow:{flow_id}",
        )

    # ── DEX Order Book ───────────────────────────────────────────────

    async def get_dex_rate(self) -> Optional[float]:
        """
        Query the XRPL DEX order book for the current RLUSD/CREDX rate.

        Returns the best available rate, or None if no offers exist.
        """
        client = self._get_client()

        try:
            book = client.request(
                BookOffers(
                    taker_gets=IssuedCurrencyAmount(
                        currency=self._settings.CREDX_CURRENCY,
                        issuer=self._settings.CREDX_ISSUER,
                        value="1",
                    ),
                    taker_pays=IssuedCurrencyAmount(
                        currency=self._settings.RLUSD_CURRENCY,
                        issuer=self._settings.RLUSD_ISSUER,
                        value="1",
                    ),
                    limit=5,
                )
            )

            offers = book.result.get("offers", [])
            if offers:
                best = offers[0]
                gets = float(best.get("TakerGets", {}).get("value", "0"))
                pays = float(best.get("TakerPays", {}).get("value", "0"))
                if pays > 0:
                    rate = gets / pays  # CREDX per RLUSD
                    logger.info("DEX rate: 1 RLUSD = %.4f CREDX", rate)
                    return rate

            logger.info("No DEX offers found, using configured rate")
            return None

        except Exception as exc:
            logger.warning("DEX rate query failed: %s", exc)
            return None
