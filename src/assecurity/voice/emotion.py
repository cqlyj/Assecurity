"""Emotion recognition from raw audio via SpeechBrain wav2vec2-IEMOCAP."""

from __future__ import annotations

from dataclasses import dataclass, field

_classifier = None


def _get_classifier():
    global _classifier
    if _classifier is None:
        from speechbrain.inference.interfaces import foreign_class

        _classifier = foreign_class(
            source="speechbrain/emotion-recognition-wav2vec2-IEMOCAP",
            pymodule_file="custom_interface.py",
            classname="CustomEncoderWav2vec2Classifier",
        )
    return _classifier


LABELS = ["angry", "happy", "neutral", "sad"]


@dataclass
class EmotionResult:
    label: str = "neutral"
    probabilities: dict[str, float] = field(default_factory=dict)
    score: float = 0.0


def classify_emotion(audio_path: str) -> EmotionResult:
    classifier = _get_classifier()
    out_prob, score, index, text_lab = classifier.classify_file(audio_path)

    probs_tensor = out_prob.squeeze()
    probs = {}
    for i, label in enumerate(LABELS):
        if i < len(probs_tensor):
            probs[label] = float(probs_tensor[i])

    return EmotionResult(
        label=text_lab[0] if text_lab else "neutral",
        probabilities=probs,
        score=float(score.squeeze()) if score is not None else 0.0,
    )
