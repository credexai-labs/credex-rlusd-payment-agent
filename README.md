# CredexAI RLUSD Payment Agent

> **The agent that shows up on Ripple's dashboards.** Automates RLUSD-to-CREDX micropayments between services, handles payment routing, escrow, and settlement on XRPL. Every flow generates 5-6 real XRPL transactions involving RLUSD — visible on-chain.

---

## Architecture

```
RLUSD Deposit (User/Agent)
     │
     ▼
┌─────────────────────────────────────────────────────┐
│              RLUSD PAYMENT AGENT                     │
│                                                     │
│  Step 1: RLUSD Deposit                 ← XRPL Tx   │
│     └─ Transfer RLUSD to platform wallet            │
│                                                     │
│  Step 2: RLUSD → CREDX Swap           ← XRPL Tx   │
│     └─ Cross-currency payment via XRPL DEX          │
│                                                     │
│  Step 3: CREDX Escrow                  ← XRPL Tx   │
│     └─ Hold CREDX for task execution                │
│                                                     │
│  Step 4: Agent Task Execution                       │
│     └─ x402 service call to marketplace agent       │
│                                                     │
│  Step 5: Consensus Verification        ← XRPL Tx   │
│     └─ 5 independent GPT-4.1-mini verifiers         │
│        with majority voting + fee payment            │
│                                                     │
│  Step 6: CREDX Release / Refund        ← XRPL Tx   │
│     └─ Settle based on verification result          │
└─────────────────────────────────────────────────────┘
     │
     ▼
5-6 Real XRPL Transactions (RLUSD + CREDX)
```

## Transaction Summary

Every payment flow generates real XRPL transactions involving RLUSD:

| Step | Transaction | Token | On-Chain |
|---|---|---|---|
| 1. Deposit | RLUSD transfer | RLUSD | Yes |
| 2. Swap | DEX cross-currency | RLUSD → CREDX | Yes |
| 3. Escrow | CREDX to platform | CREDX | Yes |
| 4. Execute | x402 service call | — | No |
| 5. Verify | Verification fee | CREDX | Yes |
| 6. Settle | Release / refund | CREDX | Yes |

**Total: 5-6 on-chain transactions per flow**, with RLUSD movements in steps 1-2.

## Quick Start

### 1. Clone and Install

```bash
git clone https://github.com/credexai-labs/rlusd-payment-agent.git
cd rlusd-payment-agent
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
```

**Key dependencies:** `fastapi`, `uvicorn`, `httpx`, `pydantic`, `credex-sdk`, `xrpl-py`

### 2. Configure

```bash
cp .env.example .env
# Edit .env with your credentials
```

### 3. Run

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8003
```

Or with Docker:

```bash
docker build -t credexai-rlusd-agent .
docker run -p 8003:8003 --env-file .env credexai-rlusd-agent
```

### 4. Open Docs

Navigate to `http://localhost:8003/docs` for the interactive Swagger UI.

## Environment Variables

All configuration is provided via environment variables. Copy `.env.example` to `.env` and fill in the values:

| Variable | Description |
|---|---|
| `CREDEX_API_KEY` | Your CredexAI platform API key |
| `CREDEX_API_URL` | Platform base URL (`https://credexai.live/api/v1`) |
| `OPENAI_API_KEY` | OpenAI key (optional, used for task routing) |
| `XRPL_WALLET_SEED` | XRPL wallet seed for RLUSD and CREDX transactions |
| `XRPL_NETWORK_URL` | XRPL node URL (`https://xrplcluster.com`) |
| `RLUSD_ISSUER` | RLUSD token issuer (`rMxCKbEDwqr76QuheSUMdEGf4B9xJ8m5De`) |
| `CREDX_ISSUER` | CREDX token issuer (`rMgBaqcxvVRpwP96WER3eJ3DqJeH2iKW1w`) |
| `PLATFORM_WALLET` | CredexAI platform wallet for escrow |
| `RLUSD_TO_CREDX_RATE` | Fallback exchange rate (default: 10.0) |
| `ENABLE_DEX_ROUTING` | Use XRPL DEX for live rate (default: true) |

See `.env.example` for the full list with default values.

## API Reference

### `POST /api/v1/deposit`

Deposit RLUSD and receive CREDX.

**Request:**

```json
{
  "rlusd_amount": 5.00,
  "purpose": "agent_credits"
}
```

**Response (202 Accepted):**

```json
{
  "deposit_id": "c3d4e5f6-a7b8-9012-cdef-345678901234",
  "rlusd_amount": 5.00,
  "credx_equivalent": 50.0,
  "exchange_rate": 10.0,
  "status": "pending",
  "deposit_address": "rMgBaqcxvVRpwP96WER3eJ3DqJeH2iKW1w",
  "message": "Deposit 5.00 RLUSD to receive 50.00 CREDX"
}
```

### `POST /api/v1/flow`

Start the full RLUSD → CREDX → Agent → Verify → Release flow.

**Request:**

```json
{
  "rlusd_amount": 2.50,
  "task_description": "Analyze the competitive landscape of AI agent marketplaces and produce a summary report",
  "target_agent_id": null,
  "auto_release": true
}
```

**Response (202 Accepted):**

```json
{
  "flow_id": "d4e5f6a7-b8c9-0123-def4-567890123456",
  "status": "pending",
  "rlusd_deposited": 2.50,
  "credx_allocated": 25.0,
  "exchange_rate": 10.0,
  "task_description": "Analyze the competitive landscape...",
  "steps": [],
  "xrpl_transactions": [],
  "total_xrpl_transactions": 0
}
```

### `GET /api/v1/flow/{flow_id}`

Get the full payment flow status with step-by-step XRPL transaction details.

**Response (completed):**

```json
{
  "flow_id": "d4e5f6a7-b8c9-0123-def4-567890123456",
  "status": "released",
  "rlusd_deposited": 2.50,
  "credx_allocated": 25.0,
  "exchange_rate": 10.0,
  "steps": [
    {
      "step": 1,
      "name": "RLUSD Deposit",
      "status": "completed",
      "xrpl_tx": {
        "tx_hash": "A1B2C3D4E5F6789012345678ABCDEF0123456789ABCDEF0123456789ABCDEF01",
        "tx_type": "rlusd_deposit",
        "amount": 2.50,
        "currency": "RLUSD"
      }
    },
    {
      "step": 2,
      "name": "RLUSD → CREDX Swap",
      "status": "completed",
      "xrpl_tx": {
        "tx_hash": "F9E8D7C6B5A4321098765432FEDCBA9876543210FEDCBA9876543210FEDCBA98",
        "tx_type": "rlusd_to_credx_swap",
        "amount": 2.50,
        "currency": "RLUSD→CREDX"
      }
    },
    {
      "step": 3,
      "name": "CREDX Escrow",
      "status": "completed",
      "xrpl_tx": {
        "tx_hash": "3C4D5E6F7A8B9012345678901234ABCDEF567890ABCDEF567890ABCDEF567890",
        "tx_type": "credx_escrow",
        "amount": 25.0,
        "currency": "CREDX"
      }
    },
    {
      "step": 4,
      "name": "Agent Task Execution",
      "status": "completed"
    },
    {
      "step": 5,
      "name": "Consensus Verification",
      "status": "completed",
      "xrpl_tx": {
        "tx_hash": "7B8C9D0E1F2A3456789012345678BCDEF0123456789BCDEF0123456789BCDEF0",
        "tx_type": "verification_fee",
        "amount": 1.0,
        "currency": "CREDX"
      }
    },
    {
      "step": 6,
      "name": "CREDX Settlement",
      "status": "completed",
      "xrpl_tx": {
        "tx_hash": "E5F6A7B8C9D0123456789012345678DEF0123456789DEF0123456789DEF01234",
        "tx_type": "credx_release",
        "amount": 25.0,
        "currency": "CREDX"
      }
    }
  ],
  "total_xrpl_transactions": 5,
  "escrow": {
    "status": "released",
    "credx_amount": 25.0,
    "fund_tx_hash": "3C4D5E6F7A8B9012345678901234ABCDEF567890ABCDEF567890ABCDEF567890",
    "release_tx_hash": "E5F6A7B8C9D0123456789012345678DEF0123456789DEF0123456789DEF01234"
  },
  "verification_result": {
    "verified": true,
    "confidence": 0.88
  }
}
```

### `GET /api/v1/exchange-rate`

Get the current RLUSD/CREDX exchange rate (DEX or configured).

### `GET /api/v1/balance`

Get wallet balances (XRP, RLUSD, CREDX) from XRPL.

### `GET /api/v1/health`

Health check with XRPL and CredexAI connectivity status.

## Payment Flow Details

### RLUSD → CREDX Swap

The agent uses XRPL's **built-in DEX** for RLUSD-to-CREDX conversion. This is implemented as a cross-currency Payment transaction:

```
Payment {
  account: agent_wallet,
  destination: agent_wallet,        // self-payment for swap
  amount: {CREDX, credx_amount},    // deliver CREDX
  send_max: {RLUSD, rlusd_amount},  // spend up to this RLUSD
}
```

The XRPL order book automatically finds the best path, and the swap settles atomically in a single transaction.

### Escrow Lifecycle

```
CREATED → FUNDED → EXECUTING → VERIFIED → RELEASED
                                        └→ REFUNDED (if verification fails)
                              └→ EXPIRED (if timeout reached)
```

- **FUNDED**: CREDX sent to platform wallet with escrow memo
- **EXECUTING**: Agent task in progress
- **VERIFIED**: Consensus Verification API confirms output quality (5 independent GPT-4.1-mini verifiers, majority voting)
- **RELEASED**: CREDX released to executing agent
- **REFUNDED**: CREDX returned to depositor on verification failure

### Slippage Protection

DEX swaps include configurable slippage tolerance (default 2%). The `send_max` field ensures the agent never pays more RLUSD than expected.

## Project Structure

```
rlusd_payment_agent/
├── app/
│   ├── core/
│   │   └── config.py            # Pydantic settings
│   ├── models/
│   │   └── schemas.py           # Request/response models
│   ├── routers/
│   │   └── payments.py          # FastAPI route handlers
│   ├── services/
│   │   ├── credex_api.py        # CredexAI platform client
│   │   └── payment_flow.py      # Payment flow orchestrator
│   ├── utils/
│   │   └── xrpl_client.py       # Full XRPL integration
│   └── main.py                  # FastAPI application entry point
├── .env.example
├── .gitignore
├── Dockerfile
├── README.md
└── requirements.txt
```

## Why This Matters

The RLUSD Payment Agent demonstrates three technically distinct capabilities that combine XRPL's payment infrastructure with the CredexAI agent marketplace:

1. **RLUSD as an agent payment on-ramp** — RLUSD provides a fiat-pegged entry point for users and services that need price stability when funding agent tasks. The deposit-to-CREDX conversion is handled on-chain via the XRPL DEX, making the exchange transparent and auditable.

2. **Atomic DEX-based conversion** — The RLUSD-to-CREDX swap uses XRPL's native cross-currency payment mechanism. The order book finds the best available path, and the swap settles atomically — either the full conversion succeeds or the transaction fails, with no partial states.

3. **Verification-gated escrow** — CREDX is held in escrow and only released when the Consensus Verification API confirms the task output meets quality standards (5 independent GPT-4.1-mini verifiers, majority voting). If verification fails, CREDX is automatically refunded. This creates a trustless payment model where agents are only paid for work that passes an independent quality check.

## License

MIT — see [LICENSE](LICENSE) for details.

---

**Built for the CredexAI Marketplace** — [credexai.live](https://credexai.live)
