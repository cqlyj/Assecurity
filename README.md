# Assecurity — Cognitive Agent Guard

A middleware agent that evaluates asset risk, verifies user understanding via
voice, **requires** human identity via World ID 4.0, and decides whether to
execute financial transactions. **The agent holds execution authority** — it can
refuse actions even if the user insists.

## Quick Start

```bash
# 1. Pull the LLM model
ollama pull qwen3.5:4b-q4_K_M

# 2. Install
uv sync

# 3. Copy env and fill in your keys
cp .env.example .env
# Edit .env — see comments inside for guidance

# 4. (Optional) Start local Anvil chain for transaction testing
anvil --chain-id 31337
# In another terminal, set up mock ERC-20 + fund agent wallet:
uv run python scripts/anvil_setup.py

# 5. Run
uv run assecurity
```

Open **http://localhost:8000** in your browser.

## Configuration

Secrets are loaded exclusively from `.env` (gitignored). **Never put real keys
in `config.py`** — it uses `SecretStr` types to prevent accidental exposure.

```bash
cp .env.example .env   # .env.example is committed; .env is gitignored
```

Key variables:

| Variable                   | Purpose                           | Default                         |
| -------------------------- | --------------------------------- | ------------------------------- |
| `OLLAMA_BASE_URL`          | Ollama API endpoint               | `http://localhost:11434`        |
| `OLLAMA_MODEL`             | LLM model name                    | `qwen3.5:4b-q4_K_M`             |
| `WORLD_RP_ID`              | World ID RP identifier            | `rp_staging_placeholder`        |
| `WORLD_RP_SIGNING_KEY`     | World ID RP signing key (secret)  | empty                           |
| `WORLD_CHAIN_RPC_URL`      | Chain RPC URL                     | `http://127.0.0.1:8545` (Anvil) |
| `CHAIN_ID`                 | Chain ID                          | `31337` (Anvil)                 |
| `AGENT_WALLET_PRIVATE_KEY` | Agent wallet private key (secret) | empty                           |

When `WORLD_RP_ID` starts with `rp_staging`, the simulation endpoint is
enabled for local testing. Set real credentials to disable it.

## Architecture

```
src/assecurity/
├── server.py            FastAPI app + static UI serving
├── config.py            Pydantic settings (SecretStr for secrets)
├── db.py                SQLite: sessions, reputation, audit, agentkit
├── middleware.py         AgentKit verification middleware
│
├── agent/               LangGraph state machine
│   ├── graph.py         Graph definition + session lifecycle
│   ├── nodes.py         Node functions (risk, questions, eval, decision, execution)
│   ├── prompts.py       Qwen prompt templates
│   └── state.py         GuardState TypedDict
│
├── risk/                Token risk assessment
│   ├── types.py         RiskLevel, RiskFactor, RiskAssessment
│   └── scoring.py       Composite scoring from multiple APIs
│
├── voice/               Voice analysis pipeline
│   ├── types.py         VoiceProfile model
│   ├── transcribe.py    faster-whisper STT
│   ├── emotion.py       SpeechBrain emotion recognition
│   ├── prosodic.py      librosa pause/pitch/rate analysis
│   └── pipeline.py      Parallel orchestrator
│
├── decision/            Decision engine
│   ├── types.py         DecisionAction, TransactionLimits
│   ├── engine.py        Core permission logic
│   └── limits.py        Adaptive cap computation
│
├── execution/           Transaction building
│   └── builder.py       Build + sign ERC-20 transfers (no broadcast by default)
│
├── identity/            World ID 4.0 + AgentKit
│   ├── types.py         IdentityTrust, HumanProfile
│   ├── world_id.py      RP context generation + proof verification
│   ├── agentkit.py      SIWE signing + verification
│   └── reputation.py    Per-human reputation tracking (keyed by session_id)
│
├── tools/               LangChain tool wrappers
│   ├── risk.py          DexScreener, Honeypot.is, ZARQ
│   └── voice.py         Voice pipeline tool
│
└── static/
    └── index.html       Web test console

scripts/
└── anvil_setup.py       Deploy mock ERC-20, fund agent wallet on local Anvil
```

## Flow

1. User initiates action -> agent assesses token risk via live APIs
2. **LOW** risk -> auto-approve (no verification needed)
3. **MEDIUM/HIGH** risk -> **World ID 4.0 verification is mandatory**
4. Agent generates challenging questions via Qwen LLM
5. User answers by speaking -> STT + emotion + prosodic analysis
6. Agent evaluates understanding across 5 dimensions (0-100)
7. Decision engine computes permission using risk, understanding, identity, reputation, and per-human budget
8. Agent builds + signs a real ERC-20 transfer (or blocks the action)

## Anvil Local Chain

For transaction testing, Assecurity uses a local Anvil chain by default (no
testnet faucets, no external RPC, instant blocks).

```bash
# Install Foundry (includes anvil + forge + cast)
curl -L https://foundry.paradigm.xyz | bash
foundryup

# Start Anvil
anvil --chain-id 31337

# Set up: deploy mock ERC-20, generate agent wallet, fund it
uv run python scripts/anvil_setup.py
# Follow the output to copy the private key into .env
```

The setup script will:

1. Connect to Anvil at `http://127.0.0.1:8545`
2. Generate (or use an existing) agent wallet
3. Fund it with 10 ETH from Anvil's pre-funded account
4. Deploy a MockUSD (MUSD) ERC-20 contract
5. Mint 1,000,000 MUSD to the agent wallet

### Transaction Execution Model

The agent builds and cryptographically signs real ERC-20 transfer transactions
using the agent wallet, but **does not broadcast by default**. The signed
transaction data is returned in the API response, proving the agent _could_
execute on-chain.

For testing on Anvil, use the `/tx/test-broadcast` endpoint to actually
broadcast the signed transaction.

## World ID 4.0 — Why v4.0, Not v3.0

World ID is **required** for all MEDIUM and HIGH risk actions. It is not optional.

### What Makes v4.0 Different

| Feature            | v3.0                                               | v4.0                                             |
| ------------------ | -------------------------------------------------- | ------------------------------------------------ |
| **Nullifiers**     | Persistent identifiers (same nullifier per action) | One-time-use (replay protection only)            |
| **Stable ID**      | Nullifier served as human identifier               | `session_id` is the new stable human identifier  |
| **Session proofs** | Not available                                      | Core feature — proves same human across sessions |
| **Continuity**     | Tied to action-specific nullifiers                 | `session_id` persists across all interactions    |

### How Assecurity Uses v4.0 Session Proofs

- **`session_id` as stable human identifier**: All reputation, risk budgets, and understanding
  history are keyed to `session_id`, not wallet address, not nullifier. This is only
  possible in v4.0 where `session_id` is returned from session proofs.

- **Per-human daily risk budget ($500/day)**: Tracked via `session_id`. Creating multiple
  wallets cannot bypass this limit — one human = one budget.

- **Persistent understanding reputation**: Your understanding score history accumulates
  over time via `session_id`. High reputation (from consistently good answers) unlocks
  higher limits and less friction. In v3.0 there was no stable cross-session identifier
  to enable this.

- **Anti-bot / anti-sybil for Proof of Understanding**: Without World ID, an attacker
  could use LLM farms to generate perfect answers to the understanding questions.
  World ID 4.0 session proofs ensure 1 human = 1 identity, preventing this.

### Verification Flow

```
Frontend                      Backend                     World ID
   │                             │                           │
   ├── POST /identity/rp-context ──►                         │
   │   (generates RP signature)  │                           │
   ◄── {rp_id, nonce, sig}  ────┤                           │
   │                             │                           │
   ├── IDKit 4.x opens World App ──────────────────────────►│
   │   (session proof created)   │                           │
   ◄── proof_payload ────────────┼───────────────────────────┤
   │                             │                           │
   ├── POST /guard/{id}/identity ──► POST /api/v4/verify/{rp_id}
   │                             │   → extracts session_id   │
   │                             │   → loads reputation      │
   ◄── {identity_trust, session_id, reputation, budget}      │
```

For **local testing**, use the "Simulate Session Proof" button which creates a
deterministic `session_id` and loads/creates reputation without requiring the
World App. Simulation is only available when `WORLD_RP_ID` is a staging
placeholder.

## AgentKit Integration

Assecurity uses World AgentKit in two ways:

### Server-Side: API Protection

The `AgentKitMiddleware` verifies SIWE-signed headers on `/guard/*` endpoints.
Agent consumers must provide a valid `agentkit` header; regular browser users
skip this check.

### Client-Side: Agent Signing (Testable)

The agent can sign SIWE messages to access x402-protected services. Test the
round-trip with these dev endpoints:

```bash
# 1. Sign a SIWE message with the agent wallet
curl -s -X POST http://localhost:8000/agentkit/test-sign | jq .

# 2. Verify the signed payload (copy the "agentkit" field from step 1)
curl -s -X POST http://localhost:8000/agentkit/test-verify \
  -H "Content-Type: application/json" \
  -d '{"agentkit": "<base64-payload-from-step-1>"}' | jq .
```

## API Endpoints

| Method | Path                          | Description                     |
| ------ | ----------------------------- | ------------------------------- |
| `GET`  | `/`                           | Web test console                |
| `GET`  | `/health`                     | Health check (Ollama status)    |
| `POST` | `/guard/start`                | Start a guard session           |
| `POST` | `/guard/{id}/audio`           | Upload voice recording          |
| `POST` | `/guard/{id}/identity`        | Submit World ID proof           |
| `POST` | `/guard/{id}/verify-simulate` | Simulate World ID (dev only)    |
| `GET`  | `/guard/{id}`                 | Poll session state              |
| `POST` | `/guard/{id}/confirm`         | Confirm/cancel after warnings   |
| `POST` | `/identity/rp-context`        | Generate RP signature for IDKit |
| `POST` | `/identity/verify`            | Verify World ID proof           |
| `GET`  | `/identity/mode`              | Check World ID config mode      |
| `POST` | `/agentkit/test-sign`         | Sign SIWE message (dev)         |
| `POST` | `/agentkit/test-verify`       | Verify SIWE payload (dev)       |
| `POST` | `/tx/test-sign`               | Build + sign ERC-20 tx (dev)    |
| `POST` | `/tx/test-broadcast`          | Sign + broadcast to Anvil (dev) |

## Decision Matrix

| Risk   | World ID     | Understanding | Result                                    |
| ------ | ------------ | ------------- | ----------------------------------------- |
| LOW    | Any          | N/A           | Auto-approve                              |
| MEDIUM | Not verified | N/A           | **REQUIRE_IDENTITY** — must verify first  |
| MEDIUM | Verified     | < 20          | **BLOCK**                                 |
| MEDIUM | Verified     | 20-49         | Approve with strict limits ($200 cap)     |
| MEDIUM | Verified     | 50+           | Approve with soft limits ($1000 cap)      |
| HIGH   | Not verified | N/A           | **REQUIRE_IDENTITY** — must verify first  |
| HIGH   | Verified     | < 40          | **BLOCK** (can retry)                     |
| HIGH   | Verified     | 40-69         | Approve with limits (reputation-adjusted) |
| HIGH   | Verified     | 70+           | Approve with light limits                 |

All limits for verified users are further adjusted by:

- **Reputation score** (0-100): Higher reputation -> higher caps
- **Daily risk budget** ($500/day): Per-human via `session_id`

## Tech Stack

| Component | Technology                                         |
| --------- | -------------------------------------------------- |
| Agent     | LangGraph state machine                            |
| LLM       | Qwen 3.5 4B via Ollama (local)                     |
| Voice     | faster-whisper + SpeechBrain + librosa             |
| Risk data | DexScreener + Honeypot.is + ZARQ MCP               |
| Identity  | World ID 4.0 session proofs + AgentKit             |
| Execution | web3.py + eth-account (build + sign, no broadcast) |
| Chain     | Local Anvil (default) / any EVM chain              |
| Server    | FastAPI + uvicorn                                  |
| Storage   | SQLite (sessions, reputation, audit)               |
| Runtime   | Python 3.13 (UV)                                   |
