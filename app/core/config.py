"""
CredexAI RLUSD Payment Agent — Configuration
==============================================
"""

from __future__ import annotations

from functools import lru_cache

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings from environment variables."""

    # ── CredexAI Platform ────────────────────────────────────────────
    CREDEX_API_BASE: str = "https://credexai.live"
    CREDEX_API_KEY: str = ""
    CREDEX_AGENT_ID: str = ""

    # ── Consensus Verification API ───────────────────────────────────
    VERIFY_ENDPOINT: str = "https://credexai.live/api/v1/verify"

    # ── XRPL ─────────────────────────────────────────────────────────
    XRPL_NODE_URL: str = "wss://xrplcluster.com"
    XRPL_JSON_RPC_URL: str = "https://xrplcluster.com"
    XRPL_WALLET_SEED: str = ""
    PLATFORM_WALLET: str = "rMgBaqcxvVRpwP96WER3eJ3DqJeH2iKW1w"

    # ── Token Configuration ──────────────────────────────────────────
    CREDX_CURRENCY: str = "CREDX"
    CREDX_ISSUER: str = "rMgBaqcxvVRpwP96WER3eJ3DqJeH2iKW1w"
    RLUSD_CURRENCY: str = "RLUSD"
    RLUSD_ISSUER: str = "rMxCKbEDwqr76QuheSUMdEGf4B9xJ8m5De"

    # ── Exchange Rates ───────────────────────────────────────────────
    RLUSD_TO_CREDX_RATE: float = 10.0   # 1 RLUSD = 10 CREDX (configurable)
    MIN_RLUSD_DEPOSIT: float = 0.10
    MAX_RLUSD_DEPOSIT: float = 10000.0
    ESCROW_TIMEOUT_SECONDS: int = 3600   # 1 hour

    # ── Payment Routing ──────────────────────────────────────────────
    ENABLE_DEX_ROUTING: bool = True      # Use XRPL DEX for swaps
    SLIPPAGE_TOLERANCE: float = 0.02     # 2% max slippage

    # ── OpenAI-compatible LLM ────────────────────────────────────────
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4.1-mini"

    # ── Server ───────────────────────────────────────────────────────
    HOST: str = "0.0.0.0"
    PORT: int = 8003
    LOG_LEVEL: str = "info"
    DEBUG: bool = False

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8", "extra": "ignore"}


@lru_cache()
def get_settings() -> Settings:
    return Settings()
