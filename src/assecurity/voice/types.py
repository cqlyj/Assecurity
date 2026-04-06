from __future__ import annotations

from pydantic import BaseModel


class VoiceProfile(BaseModel):
    transcript: str = ""
    emotion_label: str = "neutral"
    emotion_probs: dict[str, float] = {}
    pause_count: int = 0
    pause_ratio: float = 0.0
    speech_rate: float = 0.0  # words per second
    rate_variability: float = 0.0
    pitch_mean: float = 0.0
    pitch_std: float = 0.0
    filler_count: int = 0
    segment_confidences: list[float] = []
    duration_seconds: float = 0.0
