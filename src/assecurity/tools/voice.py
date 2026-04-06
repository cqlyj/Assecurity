"""Voice processing — wraps the STT + emotion + prosodic pipeline."""

from __future__ import annotations

from assecurity.voice.pipeline import process_audio
from assecurity.voice.types import VoiceProfile


def get_voice_profile(audio_path: str) -> VoiceProfile:
    """Run the full voice analysis pipeline on an audio file."""
    return process_audio(audio_path)
