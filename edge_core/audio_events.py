"""Audio event analytics (glass break, alarm/siren, scream/shouting) using pure NumPy DSP."""

from __future__ import annotations

import io
import wave
from typing import Any

import numpy as np


def analyze_audio_samples(samples: np.ndarray, sample_rate: int = 16000) -> dict[str, Any]:
    """
    Classify a 1-D float/int16 PCM audio signal into:
    - glass_break: high-frequency (>3000 Hz) + high zero-crossing rate + sharp energy
    - alarm_siren: strong narrowband spectral peak in 700-3000 Hz
    - scream_shout: high RMS energy in 300-2500 Hz
    - normal
    """
    if samples.size == 0:
        return {"event_type": "normal", "detected": False, "rms": 0.0, "dominant_hz": 0.0, "confidence": 0.0}

    sig = samples.astype(np.float32)
    max_abs = float(np.max(np.abs(sig)))
    if samples.dtype == np.int16 or max_abs > 2.0:
        sig = sig / 32768.0

    rms = float(np.sqrt(np.mean(sig ** 2)))
    if rms < 0.03:
        return {"event_type": "normal", "detected": False, "rms": round(rms, 4), "dominant_hz": 0.0, "confidence": 0.1}

    # Zero-crossing rate
    zcr = float(np.mean(np.abs(np.diff(np.signbit(sig)))))

    # FFT spectrum
    spectrum = np.abs(np.fft.rfft(sig))
    freqs = np.fft.rfftfreq(len(sig), d=1.0 / sample_rate)
    dom_idx = int(np.argmax(spectrum))
    dominant_hz = float(freqs[dom_idx]) if len(freqs) else 0.0

    total_energy = float(np.sum(spectrum ** 2)) + 1e-9
    peak_ratio = float((spectrum[dom_idx] ** 2) / total_energy)
    hf_energy_ratio = float(np.sum((spectrum[freqs >= 3000.0]) ** 2) / total_energy)

    if hf_energy_ratio > 0.45 and zcr > 0.25:
        return {
            "event_type": "glass_break",
            "detected": True,
            "rms": round(rms, 4),
            "dominant_hz": round(dominant_hz, 1),
            "confidence": round(min(0.96, 0.65 + hf_energy_ratio * 0.4), 2),
        }

    if 700.0 <= dominant_hz <= 3000.0 and peak_ratio > 0.35:
        return {
            "event_type": "alarm_siren",
            "detected": True,
            "rms": round(rms, 4),
            "dominant_hz": round(dominant_hz, 1),
            "confidence": round(min(0.95, 0.6 + peak_ratio * 0.4), 2),
        }

    if rms >= 0.20 and 250.0 <= dominant_hz <= 2500.0:
        return {
            "event_type": "scream_shout",
            "detected": True,
            "rms": round(rms, 4),
            "dominant_hz": round(dominant_hz, 1),
            "confidence": round(min(0.90, 0.55 + rms * 0.5), 2),
        }

    return {
        "event_type": "normal",
        "detected": False,
        "rms": round(rms, 4),
        "dominant_hz": round(dominant_hz, 1),
        "confidence": 0.2,
    }


def analyze_wav_bytes(wav_bytes: bytes) -> dict[str, Any]:
    """Decode WAV bytes and run audio event classification."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        sr = wf.getframerate()
        raw = wf.readframes(wf.getnframes())
        arr = np.frombuffer(raw, dtype=np.int16)
    return analyze_audio_samples(arr, sample_rate=sr)
