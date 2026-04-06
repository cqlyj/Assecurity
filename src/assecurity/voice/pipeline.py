"""Unified voice processing pipeline — runs STT, emotion, and prosodics."""

from __future__ import annotations

import concurrent.futures
import logging

from assecurity.voice.types import VoiceProfile

log = logging.getLogger(__name__)


def process_audio(audio_path: str) -> VoiceProfile:
    """Run the full voice analysis pipeline on an audio file.

    Stages run in parallel where possible:
      1. faster-whisper STT  (needs to complete first for transcript)
      2. SpeechBrain emotion  (independent of transcript)
      3. librosa prosodics   (uses transcript + word timestamps from stage 1)
    """
    from assecurity.voice.transcribe import transcribe
    from assecurity.voice.emotion import classify_emotion
    from assecurity.voice.prosodic import extract_prosodic_features

    # Stage 1 + 2 in parallel (emotion doesn't need transcript)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        transcript_future = pool.submit(transcribe, audio_path)
        emotion_future = pool.submit(classify_emotion, audio_path)

        transcript_result = transcript_future.result()
        try:
            emotion_result = emotion_future.result()
        except Exception as e:
            log.warning("Emotion classification failed: %s", e)
            from assecurity.voice.emotion import EmotionResult
            emotion_result = EmotionResult()

    # Stage 3: prosodics (needs transcript output)
    try:
        prosodic_result = extract_prosodic_features(
            audio_path,
            transcript=transcript_result.text,
            word_timestamps=transcript_result.word_timestamps,
            duration=transcript_result.duration,
        )
    except Exception as e:
        log.warning("Prosodic extraction failed: %s", e)
        from assecurity.voice.prosodic import ProsodicFeatures
        prosodic_result = ProsodicFeatures()

    return VoiceProfile(
        transcript=transcript_result.text,
        emotion_label=emotion_result.label,
        emotion_probs=emotion_result.probabilities,
        pause_count=prosodic_result.pause_count,
        pause_ratio=prosodic_result.pause_ratio,
        speech_rate=prosodic_result.speech_rate,
        rate_variability=prosodic_result.rate_variability,
        pitch_mean=prosodic_result.pitch_mean,
        pitch_std=prosodic_result.pitch_std,
        filler_count=prosodic_result.filler_count,
        segment_confidences=transcript_result.segment_confidences,
        duration_seconds=transcript_result.duration,
    )
