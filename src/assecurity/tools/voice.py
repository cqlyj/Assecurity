"""Voice processing tool for the agent."""

from __future__ import annotations

from langchain_core.tools import tool

from assecurity.voice.pipeline import process_audio
from assecurity.voice.types import VoiceProfile


@tool
def analyze_voice(audio_path: str) -> dict:
    """Process a voice recording: transcribe, detect emotion, extract prosodic features."""
    profile = process_audio(audio_path)
    return profile.model_dump()


def get_voice_profile(audio_path: str) -> VoiceProfile:
    """Direct call (non-tool) for use in graph nodes."""
    return process_audio(audio_path)
