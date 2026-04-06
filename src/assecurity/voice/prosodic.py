"""Prosodic feature extraction via librosa — pauses, pitch, speech rate."""

from __future__ import annotations

import re
from dataclasses import dataclass

import librosa
import numpy as np


FILLER_WORDS = {
    "um",
    "uh",
    "uhm",
    "erm",
    "er",
    "like",
    "you know",
    "i mean",
    "basically",
    "actually",
    "right",
}


@dataclass
class ProsodicFeatures:
    pause_count: int = 0
    pause_ratio: float = 0.0
    speech_rate: float = 0.0
    rate_variability: float = 0.0
    pitch_mean: float = 0.0
    pitch_std: float = 0.0
    filler_count: int = 0
    energy_mean: float = 0.0
    energy_std: float = 0.0


def extract_prosodic_features(
    audio_path: str,
    transcript: str = "",
    word_timestamps: list[dict] | None = None,
    duration: float = 0.0,
) -> ProsodicFeatures:
    y, sr = librosa.load(audio_path, sr=16000)
    if duration <= 0:
        duration = len(y) / sr

    # Pitch (F0) via pYIN
    f0, _, _ = librosa.pyin(y, fmin=50, fmax=500, sr=sr)
    f0_valid = f0[~np.isnan(f0)] if f0 is not None else np.array([])
    pitch_mean = float(np.mean(f0_valid)) if len(f0_valid) > 0 else 0.0
    pitch_std = float(np.std(f0_valid)) if len(f0_valid) > 0 else 0.0

    # Energy (RMS)
    rms = librosa.feature.rms(y=y)[0]
    energy_mean = float(np.mean(rms))
    energy_std = float(np.std(rms))

    # Pause detection via energy threshold
    frame_length = 2048
    hop_length = 512
    frames = librosa.util.frame(y, frame_length=frame_length, hop_length=hop_length)
    frame_energy = np.sqrt(np.mean(frames**2, axis=0))
    threshold = np.percentile(frame_energy, 20) * 1.5
    silence_frames = frame_energy < threshold
    frame_duration = hop_length / sr

    pause_count = 0
    pause_total = 0.0
    in_pause = False
    current_pause = 0.0
    min_pause_sec = 0.3

    for is_silent in silence_frames:
        if is_silent:
            current_pause += frame_duration
            in_pause = True
        else:
            if in_pause and current_pause >= min_pause_sec:
                pause_count += 1
                pause_total += current_pause
            current_pause = 0.0
            in_pause = False

    if in_pause and current_pause >= min_pause_sec:
        pause_count += 1
        pause_total += current_pause

    pause_ratio = pause_total / duration if duration > 0 else 0.0

    # Speech rate from word timestamps
    speech_rate = 0.0
    rate_variability = 0.0
    if word_timestamps and len(word_timestamps) > 1:
        word_count = len(word_timestamps)
        speech_duration = word_timestamps[-1]["end"] - word_timestamps[0]["start"]
        speech_rate = word_count / speech_duration if speech_duration > 0 else 0.0

        gaps = [
            word_timestamps[i + 1]["start"] - word_timestamps[i]["end"]
            for i in range(len(word_timestamps) - 1)
        ]
        rate_variability = float(np.std(gaps)) if gaps else 0.0
    elif transcript and duration > 0:
        words = transcript.split()
        speech_rate = len(words) / duration

    # Filler word count
    filler_count = 0
    if transcript:
        lower = transcript.lower()
        for filler in FILLER_WORDS:
            filler_count += len(re.findall(r"\b" + re.escape(filler) + r"\b", lower))

    return ProsodicFeatures(
        pause_count=pause_count,
        pause_ratio=round(pause_ratio, 3),
        speech_rate=round(speech_rate, 2),
        rate_variability=round(rate_variability, 4),
        pitch_mean=round(pitch_mean, 1),
        pitch_std=round(pitch_std, 1),
        filler_count=filler_count,
        energy_mean=round(energy_mean, 6),
        energy_std=round(energy_std, 6),
    )
