"""
CredexAI RLUSD Payment Agent
==============================
FastAPI application entry point.

The agent that shows up on Ripple's dashboards. Automates RLUSD-to-CREDX
micropayments, handles payment routing, escrow, and settlement on XRPL.
Every flow generates real XRPL transactions involving RLUSD that Ripple
can see on-chain.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import get_settings
from app.routers.payments import router as payments_router

settings = get_settings()

# ── Logging ──────────────────────────────────────────────────────────

logging.basicConfig(
    level=getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)

logger = logging.getLogger(__name__)

# ── Application ──────────────────────────────────────────────────────

app = FastAPI(
    title="CredexAI RLUSD Payment Agent",
    description=(
        "RLUSD-to-CREDX payment agent that automates the full lifecycle: "
        "RLUSD deposit, CREDX allocation via XRPL DEX, escrow for agent "
        "task execution, consensus verification, and settlement. Every flow "
        "generates 5-6 real XRPL transactions involving RLUSD — visible on "
        "Ripple's monitoring dashboards."
    ),
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    contact={
        "name": "CredexAI Labs",
        "url": "https://credexai.live",
        "email": "dev@credexai.live",
    },
    license_info={
        "name": "MIT",
        "url": "https://opensource.org/licenses/MIT",
    },
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(payments_router)


# ── Root ─────────────────────────────────────────────────────────────

@app.get("/", tags=["root"])
async def root():
    return {
        "service": "credexai-rlusd-payment-agent",
        "version": "1.0.0",
        "description": "RLUSD Payment Agent for the CredexAI Marketplace",
        "docs": "/docs",
        "platform": "https://credexai.live",
        "rlusd_issuer": settings.RLUSD_ISSUER,
        "credx_issuer": settings.CREDX_ISSUER,
        "endpoints": {
            "deposit": "POST /api/v1/deposit",
            "deposit_status": "GET /api/v1/deposit/{deposit_id}",
            "payment_flow": "POST /api/v1/flow",
            "flow_status": "GET /api/v1/flow/{flow_id}",
            "list_flows": "GET /api/v1/flows",
            "exchange_rate": "GET /api/v1/exchange-rate",
            "balance": "GET /api/v1/balance",
            "health": "GET /api/v1/health",
        },
    }


@app.on_event("startup")
async def startup_event():
    logger.info("CredexAI RLUSD Payment Agent starting on %s:%d", settings.HOST, settings.PORT)
    logger.info("XRPL Node: %s", settings.XRPL_NODE_URL)
    logger.info("RLUSD Issuer: %s", settings.RLUSD_ISSUER)
    logger.info("CREDX Issuer: %s", settings.CREDX_ISSUER)
    logger.info("Exchange Rate: 1 RLUSD = %.2f CREDX", settings.RLUSD_TO_CREDX_RATE)


@app.on_event("shutdown")
async def shutdown_event():
    logger.info("CredexAI RLUSD Payment Agent shutting down")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=settings.DEBUG,
        log_level=settings.LOG_LEVEL,
    )
