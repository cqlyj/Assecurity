#!/usr/bin/env bash
# ==============================================================
# Assecurity API Demo — curl walkthrough
# ==============================================================
#
# This script walks through the full API flow using curl.
# You need the server running first:
#
#   uv run assecurity            # starts on port 8000
#
# Then in another terminal:
#
#   bash draft/demo_api.sh
#
# ==============================================================

set -euo pipefail
BASE="http://localhost:8000"

blue()  { printf "\033[1;34m%s\033[0m\n" "$*"; }
green() { printf "\033[1;32m%s\033[0m\n" "$*"; }
red()   { printf "\033[1;31m%s\033[0m\n" "$*"; }
dim()   { printf "\033[2m%s\033[0m\n" "$*"; }

# ── 1. Health check ─────────────────────────────────────────
blue "1. Health check"
HEALTH=$(curl -s "$BASE/health")
echo "   $HEALTH"
echo

# ── 2. Start guard session (safe token) ─────────────────────
blue "2. Guard session — safe token (WETH)"
dim "   POST /guard/start  token=0xC02...Cc2  amount=100"
SAFE=$(curl -s -X POST "$BASE/guard/start" \
  -H "Content-Type: application/json" \
  -d '{
    "token_address": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
    "chain_id": "1",
    "action_type": "swap",
    "amount": 100
  }')

RISK_LEVEL=$(echo "$SAFE" | python3 -c "import sys,json; print(json.load(sys.stdin)['risk_level'])")
DECISION=$(echo "$SAFE" | python3 -c "import sys,json; print(json.load(sys.stdin)['decision'])")
echo "   Risk:     $RISK_LEVEL"
echo "   Decision: $DECISION"

if [ "$DECISION" = "APPROVE" ]; then
  green "   --> Auto-approved (LOW risk). No questions needed."
else
  echo "   --> Unexpected: $DECISION"
fi
echo

# ── 3. Start guard session (unknown token) ──────────────────
blue "3. Guard session — unknown token"
dim "   POST /guard/start  token=0xDEAD...0001  amount=500"
RISKY=$(curl -s -X POST "$BASE/guard/start" \
  -H "Content-Type: application/json" \
  -d '{
    "token_address": "0xDEADBEEF00000000000000000000000000000001",
    "chain_id": "1",
    "action_type": "swap",
    "amount": 500
  }')

SID=$(echo "$RISKY" | python3 -c "import sys,json; print(json.load(sys.stdin)['session_id'])")
RISK_LEVEL=$(echo "$RISKY" | python3 -c "import sys,json; print(json.load(sys.stdin)['risk_level'])")
QUESTIONS=$(echo "$RISKY" | python3 -c "import sys,json; qs=json.load(sys.stdin)['questions']; [print(f\"   Q{q.get('id','?')}: {q.get('text','')[:80]}\") for q in qs]")

echo "   Session:  $SID"
echo "   Risk:     $RISK_LEVEL"
echo "   Questions:"
echo "$QUESTIONS"
echo

# ── 4. Poll session state ───────────────────────────────────
blue "4. Poll session"
dim "   GET /guard/$SID"
STATUS=$(curl -s "$BASE/guard/$SID")
echo "   decision: $(echo "$STATUS" | python3 -c "import sys,json; print(json.load(sys.stdin).get('decision',''))")"
echo "   (empty = waiting for voice input)"
echo

# ── 5. Upload audio ─────────────────────────────────────────
blue "5. Upload voice answer"

# Check if a sample WAV exists
if [ -f "draft/sample_answer.wav" ]; then
  AUDIO_FILE="draft/sample_answer.wav"
  echo "   Using draft/sample_answer.wav"
else
  echo "   No sample audio found."
  echo "   Create one with:  python draft/generate_test_audio.py"
  echo "   Or record one:    rec -r 16000 -c 1 -b 16 draft/sample_answer.wav"
  echo
  echo "   Then upload it:"
  dim "   curl -X POST $BASE/guard/$SID/audio -F audio=@draft/sample_answer.wav"
  echo
  echo "   Skipping this step. See README for full flow."
  echo
  blue "6. Confirm / Cancel (once you have a decision)"
  dim "   curl -X POST $BASE/guard/$SID/confirm -H 'Content-Type: application/json' -d '{\"confirmed\": true}'"
  dim "   curl -X POST $BASE/guard/$SID/confirm -H 'Content-Type: application/json' -d '{\"confirmed\": false}'"
  echo
  blue "Done!"
  exit 0
fi

dim "   POST /guard/$SID/audio"
AUDIO_RESULT=$(curl -s -X POST "$BASE/guard/$SID/audio" \
  -F "audio=@$AUDIO_FILE")

SCORE=$(echo "$AUDIO_RESULT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('understanding_score', 'N/A'))")
DECISION=$(echo "$AUDIO_RESULT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('decision', 'N/A'))")
TRANSCRIPT=$(echo "$AUDIO_RESULT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('transcript', '')[:100])")

echo "   Transcript: \"$TRANSCRIPT\""
echo "   Understanding Score: $SCORE"
echo "   Decision: $DECISION"
echo

# ── 6. Confirm or cancel ───────────────────────────────────
if [ "$DECISION" = "APPROVE" ]; then
  blue "6. Confirming the action"
  dim "   POST /guard/$SID/confirm"
  CONFIRM=$(curl -s -X POST "$BASE/guard/$SID/confirm" \
    -H "Content-Type: application/json" \
    -d '{"confirmed": true}')
  echo "   Final decision: $(echo "$CONFIRM" | python3 -c "import sys,json; print(json.load(sys.stdin)['decision'])")"
  green "   --> Transaction executed!"
else
  red "   --> Agent blocked/deferred the action. Decision: $DECISION"
fi

echo

# ── 7. Anvil transaction test ────────────────────────────────
blue "7. Transaction test (requires Anvil + agent wallet)"
dim "   POST /tx/test-sign"
TX_SIGN=$(curl -s -X POST "$BASE/tx/test-sign" \
  -H "Content-Type: application/json" \
  -d '{
    "token_address": "0x0000000000000000000000000000000000000001",
    "to": "0x70997970C51812dc3A010C7d01b50e0d17dc79C8",
    "amount_wei": 1000000000000000000
  }' 2>/dev/null || true)

if echo "$TX_SIGN" | python3 -c "import sys,json; d=json.load(sys.stdin); assert d.get('ok')" 2>/dev/null; then
  TX_HASH=$(echo "$TX_SIGN" | python3 -c "import sys,json; print(json.load(sys.stdin).get('tx_hash',''))")
  green "   Signed tx hash: $TX_HASH"
  dim "   (not broadcast — use /tx/test-broadcast to send to Anvil)"
else
  dim "   Skipped — no agent wallet configured or Anvil not running."
fi

echo

# ── 8. AgentKit round-trip test ──────────────────────────────
blue "8. AgentKit signing round-trip (requires agent wallet)"
dim "   POST /agentkit/test-sign"
AK_SIGN=$(curl -s -X POST "$BASE/agentkit/test-sign" 2>/dev/null || true)

if echo "$AK_SIGN" | python3 -c "import sys,json; d=json.load(sys.stdin); assert d.get('ok')" 2>/dev/null; then
  AK_PAYLOAD=$(echo "$AK_SIGN" | python3 -c "import sys,json; print(json.load(sys.stdin)['agentkit'])")
  AK_ADDR=$(echo "$AK_SIGN" | python3 -c "import sys,json; print(json.load(sys.stdin)['address'])")
  green "   Signed by: $AK_ADDR"

  dim "   POST /agentkit/test-verify"
  AK_VERIFY=$(curl -s -X POST "$BASE/agentkit/test-verify" \
    -H "Content-Type: application/json" \
    -d "{\"agentkit\": \"$AK_PAYLOAD\"}" 2>/dev/null || true)
  echo "   Verify result: $AK_VERIFY"
else
  dim "   Skipped — no agent wallet configured."
fi

echo
blue "Done!"
