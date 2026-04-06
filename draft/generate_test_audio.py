"""
Generate a sample WAV file with synthetic speech-like audio for testing.

This creates a WAV file at draft/sample_answer.wav that the demo scripts
can use. It's NOT real speech — it's noise + silence patterns that let you
test the full pipeline without a microphone.

For a real test, record your own voice:
    rec -r 16000 -c 1 -b 16 draft/sample_answer.wav

Or use the interactive demo which records from your mic:
    uv run python draft/demo_interactive.py

Run:
    uv run python draft/generate_test_audio.py
"""

import os
import sys

import numpy as np
import soundfile as sf

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def generate_speech_like_audio(
    duration: float = 12.0,
    sr: int = 16000,
) -> np.ndarray:
    """Generate audio that mimics speech patterns for pipeline testing.

    Creates segments of:
      - Voiced sound (modulated noise resembling speech)
      - Silence (pauses / hesitation)
      - Quiet segments (like "um" fillers)
    """
    segments = []

    def voiced(secs: float, freq: float = 150.0, amp: float = 0.08) -> np.ndarray:
        t = np.linspace(0, secs, int(sr * secs))
        carrier = np.sin(2 * np.pi * freq * t)
        noise = np.random.randn(len(t)) * 0.03
        envelope = np.ones(len(t))
        # Add natural amplitude variation
        mod = 0.3 * np.sin(2 * np.pi * 3.0 * t)
        return (carrier * amp + noise) * (1 + mod) * envelope

    def silence(secs: float) -> np.ndarray:
        return np.zeros(int(sr * secs))

    def filler(secs: float = 0.3) -> np.ndarray:
        t = np.linspace(0, secs, int(sr * secs))
        return np.sin(2 * np.pi * 200 * t) * 0.02

    # Simulate: "Well... [pause] I think this token [um] could be risky because..."
    segments.append(voiced(1.5, freq=140))       # "Well I think"
    segments.append(silence(0.5))                  # pause (hesitation)
    segments.append(voiced(2.0, freq=160))        # "this token could be"
    segments.append(filler(0.3))                   # "um"
    segments.append(silence(0.2))                  # brief pause
    segments.append(voiced(2.5, freq=150))        # "risky because the contract"
    segments.append(silence(0.4))                  # thinking pause
    segments.append(voiced(1.5, freq=170))        # "might prevent selling"
    segments.append(silence(0.3))                  # pause
    segments.append(voiced(2.0, freq=145))        # "my exit strategy is"
    segments.append(filler(0.2))                   # "er"
    segments.append(voiced(1.5, freq=155))        # "to sell if it drops"

    audio = np.concatenate(segments)

    # Trim or pad to exact duration
    target_len = int(sr * duration)
    if len(audio) > target_len:
        audio = audio[:target_len]
    else:
        audio = np.pad(audio, (0, target_len - len(audio)))

    # Normalize
    peak = np.max(np.abs(audio))
    if peak > 0:
        audio = audio / peak * 0.8

    return audio.astype(np.float32)


def main():
    out_dir = os.path.dirname(__file__)
    out_path = os.path.join(out_dir, "sample_answer.wav")

    print("Generating test audio...")
    audio = generate_speech_like_audio(duration=12.0)
    sf.write(out_path, audio, 16000)

    size_kb = os.path.getsize(out_path) / 1024
    print(f"  Saved: {out_path} ({size_kb:.0f} KB, 12s)")
    print()
    print("  This is synthetic audio for pipeline testing.")
    print("  The STT will produce gibberish — that's expected.")
    print("  For a real test, record your own voice:")
    print()
    print("    rec -r 16000 -c 1 -b 16 draft/sample_answer.wav")
    print()
    print("  Then re-run the demo.")


if __name__ == "__main__":
    main()
