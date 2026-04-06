"""
Assecurity Interactive Demo
============================
Walk through the full Cognitive Guard flow in your terminal:

  1. Pick a token (safe or risky)
  2. Agent assesses risk via live APIs
  3. If risky → agent asks you challenging questions
  4. You speak your answer into the mic (records WAV)
  5. Agent transcribes, analyzes tone/emotion/hesitation, scores you
  6. Decision: APPROVE / BLOCK / REQUIRE_IDENTITY

Run:
    cd /path/to/Assecurity
    uv run python draft/demo_interactive.py
"""

from __future__ import annotations

import asyncio
import json
import os
import struct
import sys
import tempfile
import time
import wave

# ── Ensure project root is importable ────────────────────────
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

# ── Patch DB to use temp file so we don't pollute the main DB ─
from assecurity import db

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
db._DB_PATH = type(db._DB_PATH)(_tmp_db.name)
_tmp_db.close()
db.init_db()


TOKENS = {
    "1": {
        "name": "WETH (Wrapped Ether)",
        "address": "0xC02aaA39b223FE8D0A0e5C4F27eAD9083C756Cc2",
        "chain": "1",
        "note": "Blue-chip, extremely safe — should auto-approve",
    },
    "2": {
        "name": "PEPE",
        "address": "0x6982508145454Ce325dDbE47a25d4ec3d2311933",
        "chain": "1",
        "note": "Meme coin, well-known — likely LOW risk",
    },
    "3": {
        "name": "Unknown / Suspicious token",
        "address": "0xDEADBEEF00000000000000000000000000000001",
        "chain": "1",
        "note": "No data anywhere — MEDIUM risk, agent will question you",
    },
    "4": {
        "name": "Custom address",
        "address": "",
        "chain": "1",
        "note": "Paste any ERC-20 address you want to test",
    },
}


def banner(text: str) -> None:
    width = max(60, len(text) + 4)
    print()
    print("=" * width)
    print(f"  {text}")
    print("=" * width)


def section(text: str) -> None:
    print(f"\n--- {text} ---")


def pretty(data: dict, indent: int = 2) -> None:
    print(json.dumps(data, indent=indent, default=str))


def record_audio_pyaudio(duration: int = 30) -> str | None:
    """Record from mic using PyAudio. Returns path to WAV file or None."""
    try:
        import pyaudio
    except ImportError:
        return None

    RATE = 16000
    CHANNELS = 1
    CHUNK = 1024
    FORMAT = pyaudio.paInt16

    pa = pyaudio.PyAudio()
    stream = pa.open(
        format=FORMAT, channels=CHANNELS, rate=RATE,
        input=True, frames_per_buffer=CHUNK,
    )

    print(f"\n  Recording... (up to {duration}s, press Ctrl+C to stop early)")
    print("  Speak your answer now!\n")

    frames = []
    try:
        for _ in range(0, int(RATE / CHUNK * duration)):
            data = stream.read(CHUNK, exception_on_overflow=False)
            frames.append(data)
    except KeyboardInterrupt:
        print("\n  (Stopped recording)")

    stream.stop_stream()
    stream.close()
    pa.terminate()

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    with wave.open(tmp.name, "wb") as wf:
        wf.setnchannels(CHANNELS)
        wf.setsampwidth(pa.get_sample_size(FORMAT))
        wf.setframerate(RATE)
        wf.writeframes(b"".join(frames))

    secs = len(frames) * CHUNK / RATE
    print(f"  Saved {secs:.1f}s of audio to {tmp.name}")
    return tmp.name


def record_audio_sox() -> str | None:
    """Record using sox/rec command line tool. Returns path or None."""
    import shutil
    import subprocess

    if not shutil.which("rec"):
        return None

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    print("\n  Recording with sox... (press Ctrl+C to stop)")
    print("  Speak your answer now!\n")
    try:
        subprocess.run(
            ["rec", "-r", "16000", "-c", "1", "-b", "16", tmp.name],
            timeout=60,
        )
    except (KeyboardInterrupt, subprocess.TimeoutExpired):
        print("\n  (Stopped recording)")
    return tmp.name


def record_audio_arecord() -> str | None:
    """Record using ALSA arecord. Returns path or None."""
    import shutil
    import subprocess

    if not shutil.which("arecord"):
        return None

    tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    tmp.close()
    print("\n  Recording with arecord... (press Ctrl+C to stop)")
    print("  Speak your answer now!\n")
    try:
        subprocess.run(
            ["arecord", "-f", "S16_LE", "-r", "16000", "-c", "1", tmp.name],
            timeout=60,
        )
    except (KeyboardInterrupt, subprocess.TimeoutExpired):
        print("\n  (Stopped recording)")
    return tmp.name


def record_audio() -> str | None:
    """Try multiple recording methods, return the first that works."""
    for method in [record_audio_pyaudio, record_audio_sox, record_audio_arecord]:
        path = method()
        if path and os.path.exists(path) and os.path.getsize(path) > 1000:
            return path
    return None


def use_existing_wav() -> str | None:
    """Let user provide a path to an existing WAV file."""
    path = input("  Path to your .wav file: ").strip().strip('"').strip("'")
    if os.path.isfile(path):
        return path
    print(f"  File not found: {path}")
    return None


async def main() -> None:
    banner("ASSECURITY — Cognitive Agent Guard Demo")

    print("""
  This demo walks you through the full guard flow:
    1. Pick a token to "trade"
    2. Agent assesses risk via live APIs (DexScreener, Honeypot.is, ZARQ)
    3. If risky: agent generates questions, you answer by voice
    4. Agent transcribes + analyzes emotion/hesitation/confidence
    5. Agent decides: APPROVE, BLOCK, or REQUIRE_IDENTITY

  Prerequisites:
    - Ollama running with qwen3.5:4b-q4_K_M
    - A microphone (or a pre-recorded .wav file)
    """)

    # ── Step 1: Pick token ─────────────────────────────────────
    section("STEP 1: Choose a token")
    for k, v in TOKENS.items():
        print(f"  [{k}] {v['name']}")
        print(f"      {v['note']}")
    print()

    choice = input("  Your choice (1-4): ").strip()
    token = TOKENS.get(choice, TOKENS["3"])

    if choice == "4":
        token["address"] = input("  Enter token address (0x...): ").strip()
        token["chain"] = input("  Chain ID (default 1): ").strip() or "1"

    amount = input(f"  Amount to swap (default 100): ").strip()
    amount = float(amount) if amount else 100.0

    print(f"\n  Token: {token['name']}")
    print(f"  Address: {token['address']}")
    print(f"  Chain: {token['chain']}")
    print(f"  Amount: {amount}")

    # ── Step 2: Risk Assessment ────────────────────────────────
    section("STEP 2: Risk Assessment")
    print("  Calling DexScreener, Honeypot.is, ZARQ MCP...", flush=True)

    from assecurity.agent.graph import run_guard_session

    t0 = time.time()
    state = await run_guard_session(
        session_id=f"demo-{int(time.time())}",
        token_address=token["address"],
        chain_id=token["chain"],
        action_type="swap",
        amount=amount,
    )
    elapsed = time.time() - t0

    print(f"  Completed in {elapsed:.1f}s\n")
    print(f"  Risk Level:  {state['risk_level']}")
    print(f"  Risk Score:  {state['risk_score']}/100")
    print(f"  Factors:     {len(state.get('risk_factors', []))}")
    for f in state.get("risk_factors", [])[:5]:
        print(f"    - [{f['category']}] {f['detail']} (severity: {f['severity']})")

    # If LOW risk, we're done
    if state.get("decision") == "APPROVE":
        banner("RESULT: APPROVED")
        print(f"  The agent auto-approved this action (LOW risk).")
        print(f"  No questions needed. Transaction would execute immediately.")
        print(f"  Limits: {json.dumps(state.get('limits', {}), default=str)}")
        cleanup()
        return

    # ── Step 3: Questions ──────────────────────────────────────
    section("STEP 3: Proof of Understanding")
    questions = state.get("questions", [])
    print(f"  The agent generated {len(questions)} questions for you:\n")
    for q in questions:
        cat = q.get("category", "?")
        text = q.get("text", "(no text)")
        print(f"  Q{q.get('id', '?')} [{cat}]:")
        print(f"    {text}\n")

    print("  You need to ANSWER these questions by SPEAKING.")
    print("  The agent will analyze not just WHAT you say,")
    print("  but HOW you say it (confidence, hesitation, emotion).\n")

    # ── Step 4: Record voice ──────────────────────────────────
    section("STEP 4: Record Your Answer")
    print("  Choose input method:")
    print("  [1] Record from microphone (needs pyaudio/sox/arecord)")
    print("  [2] Use an existing .wav file")
    print("  [3] Skip voice (use a typed answer instead)")
    print()

    input_choice = input("  Your choice (1-3): ").strip()

    audio_path = None

    if input_choice == "1":
        audio_path = record_audio()
        if not audio_path:
            print("  No recording method available.")
            print("  Install pyaudio: uv pip install pyaudio")
            print("  Or install sox: apt install sox")
            print("  Falling back to typed input...")
            input_choice = "3"

    elif input_choice == "2":
        audio_path = use_existing_wav()
        if not audio_path:
            print("  Falling back to typed input...")
            input_choice = "3"

    if input_choice == "3":
        print("\n  Type your answer to all questions (the agent will evaluate your text):")
        typed = input("  > ").strip()
        if not typed:
            typed = "I'm not sure about the risks."

        # Create a synthetic audio file with TTS-like silence
        # (prosodic/emotion features will be neutral defaults)
        import numpy as np
        import soundfile as sf

        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        sr = 16000
        silence = np.zeros(sr * 3, dtype=np.float32)
        sf.write(tmp.name, silence, sr)
        tmp.close()
        audio_path = tmp.name

        # Inject the typed text directly into the state so the LLM evaluates it
        state["transcript"] = typed
        state["voice_profile"] = {
            "transcript": typed,
            "emotion_label": "neutral",
            "emotion_probs": {"neutral": 0.8, "happy": 0.1, "sad": 0.05, "angry": 0.05},
            "pause_count": 0,
            "pause_ratio": 0.0,
            "speech_rate": 2.5,
            "rate_variability": 0.1,
            "pitch_mean": 150.0,
            "pitch_std": 20.0,
            "filler_count": 0,
            "duration_seconds": 5.0,
        }

    # ── Step 5: Voice Processing + Evaluation ─────────────────
    section("STEP 5: Voice Analysis + Answer Evaluation")

    if input_choice != "3":
        print("  Running voice pipeline...", flush=True)
        print("    - faster-whisper: transcribing speech...", flush=True)
        print("    - SpeechBrain: detecting emotion...", flush=True)
        print("    - librosa: extracting prosodic features...", flush=True)

    from assecurity.agent.graph import resume_with_audio
    from assecurity.agent.nodes import answer_evaluation_node

    if input_choice == "3":
        # Skip voice processing, go straight to LLM evaluation
        print("  Evaluating your typed answer with Qwen 3.5...", flush=True)
        t0 = time.time()
        eval_result = await answer_evaluation_node(state)
        state.update(eval_result)
        elapsed = time.time() - t0
    else:
        print("  Processing audio + evaluating with Qwen 3.5...", flush=True)
        t0 = time.time()
        state = await resume_with_audio(state, audio_path)
        elapsed = time.time() - t0

    print(f"  Completed in {elapsed:.1f}s\n")

    # Show transcript
    transcript = state.get("transcript", "(no transcript)")
    print(f"  Transcript: \"{transcript[:200]}\"")

    # Show voice profile
    vp = state.get("voice_profile", {})
    if vp and input_choice != "3":
        print(f"\n  Voice Analysis:")
        print(f"    Emotion:      {vp.get('emotion_label', '?')}")
        print(f"    Pauses:       {vp.get('pause_count', 0)} ({vp.get('pause_ratio', 0):.1%} silence)")
        print(f"    Speech rate:  {vp.get('speech_rate', 0):.1f} words/sec")
        print(f"    Filler words: {vp.get('filler_count', 0)}")
        print(f"    Pitch:        mean={vp.get('pitch_mean', 0):.0f}Hz, std={vp.get('pitch_std', 0):.0f}Hz")

    # Show evaluation scores
    dims = state.get("dimension_scores", {})
    score = state.get("understanding_score", 0)
    print(f"\n  Understanding Score: {score}/100")
    if dims:
        print(f"    Conceptual clarity: {dims.get('conceptual_clarity', 0)}/20")
        print(f"    Risk awareness:     {dims.get('risk_awareness', 0)}/20")
        print(f"    Specificity:        {dims.get('specificity', 0)}/20")
        print(f"    Consistency:        {dims.get('consistency', 0)}/20")
        print(f"    Vocal confidence:   {dims.get('vocal_confidence', 0)}/20")

    # ── Step 6: Decision ──────────────────────────────────────
    section("STEP 6: Agent Decision")

    # If we used typed input, we need to run the decision node separately
    if input_choice == "3":
        from assecurity.agent.nodes import decision_node

        dec_result = await decision_node(state)
        state.update(dec_result)

    decision = state.get("decision", "BLOCK")
    limits = state.get("limits", {})
    warnings = state.get("warnings", [])

    if decision == "APPROVE":
        banner("RESULT: APPROVED")
        print(f"  The agent approved your action with constraints:")
        max_amt = limits.get("max_amount")
        if max_amt is not None:
            print(f"    Max amount:  ${max_amt:.0f}")
        else:
            print(f"    Max amount:  unlimited")
        print(f"    Cooldown:    {limits.get('cooldown_seconds', 0)}s")
        print(f"    Confirmation required: {limits.get('requires_confirmation', False)}")
    elif decision == "REQUIRE_IDENTITY":
        banner("RESULT: IDENTITY REQUIRED")
        print(f"  The agent requires World ID verification before proceeding.")
        print(f"  Your understanding score ({score}) was too low for this risk level.")
        print(f"  Verify with World ID to get higher limits and retry.")
    else:
        banner("RESULT: BLOCKED")
        print(f"  The agent BLOCKED this transaction.")
        print(f"  Your understanding of the risks was insufficient.")

    if warnings:
        print(f"\n  Warnings:")
        for w in warnings:
            print(f"    - {w}")

    print()
    cleanup()


def cleanup():
    try:
        os.unlink(str(db._DB_PATH))
    except OSError:
        pass
    print("  (Temp database cleaned up)")
    print()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\n\n  Demo cancelled.")
        cleanup()
