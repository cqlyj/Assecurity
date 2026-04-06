"""Speech-to-text via faster-whisper (local, CTranslate2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from faster_whisper import WhisperModel

_model: WhisperModel | None = None


def _get_model() -> WhisperModel:
    global _model
    if _model is None:
        _model = WhisperModel("small", device="cpu", compute_type="int8")
    return _model


@dataclass
class TranscriptResult:
    text: str = ""
    word_timestamps: list[dict] = field(default_factory=list)
    segment_confidences: list[float] = field(default_factory=list)
    language: str = ""
    duration: float = 0.0


def transcribe(audio_path: str) -> TranscriptResult:
    model = _get_model()
    segments, info = model.transcribe(audio_path, word_timestamps=True, beam_size=5)

    text_parts: list[str] = []
    word_ts: list[dict] = []
    seg_confs: list[float] = []

    for segment in segments:
        text_parts.append(segment.text)
        seg_confs.append(segment.avg_logprob)
        if segment.words:
            for w in segment.words:
                word_ts.append({
                    "word": w.word.strip(),
                    "start": w.start,
                    "end": w.end,
                    "probability": w.probability,
                })

    return TranscriptResult(
        text=" ".join(text_parts).strip(),
        word_timestamps=word_ts,
        segment_confidences=seg_confs,
        language=info.language,
        duration=info.duration,
    )
