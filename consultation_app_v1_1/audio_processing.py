"""Conservative, in-memory DSP. No speech removal or claimed speaker separation."""

import io
import wave
import numpy as np
from scipy import signal
from fastapi import HTTPException

RATE = 16000
PROFILES = {"original", "balanced", "noise"}


def db(value):
    return float(20 * np.log10(max(float(value), 1e-10)))


def to_wav(samples):
    out = io.BytesIO()
    pcm = np.rint(np.clip(samples, -1, 1) * 32767).astype("<i2")
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return out.getvalue()


def _noise_block(samples):
    # Offline STFT, bounded attenuation (at most 6 dB). Not a voice separator.
    _, _, z = signal.stft(
        samples, fs=RATE, nperseg=512, noverlap=256, boundary="zeros", padded=True
    )
    power = np.abs(z) ** 2
    # Lowest-energy tenth of frames is only an estimate, not identified silence.
    count = max(1, power.shape[1] // 10)
    idx = np.argpartition(np.mean(power, axis=0), count - 1)[:count]
    floor = np.mean(power[:, idx], axis=1, keepdims=True)
    gain = np.sqrt(np.maximum(1 - 0.65 * floor / np.maximum(power, 1e-12), 0.25))
    gain = signal.convolve2d(
        gain, np.ones((3, 3), dtype=np.float32) / 9, mode="same", boundary="symm"
    )
    _, out = signal.istft(z * gain, fs=RATE, nperseg=512, noverlap=256, boundary=True)
    return out[: len(samples)].astype(np.float32)


def gentle_noise_reduction(samples):
    # Bounded STFT memory for 15-minute inputs, with context on each block.
    block = 30 * RATE
    overlap = RATE // 2
    out = np.empty_like(samples)
    for start in range(0, len(samples), block):
        end = min(start + block, len(samples))
        left = max(0, start - overlap)
        right = min(len(samples), end + overlap)
        cleaned = _noise_block(samples[left:right])
        out[start:end] = cleaned[start - left : end - left]
    return out


def encode_for_api(wav_bytes):
    """Keep long mono recordings under the provider's 25 MB file limit in memory."""
    import av

    if len(wav_bytes) < 24_000_000:
        return wav_bytes, "consultation.wav", "audio/wav"

    def encode(codec, fmt):
        output = io.BytesIO()
        with (
            av.open(io.BytesIO(wav_bytes)) as source,
            av.open(output, "w", format=fmt) as target,
        ):
            stream = target.add_stream(codec, rate=RATE)
            stream.layout = "mono"
            if fmt == "mp3":
                stream.bit_rate = 64000
            for frame in source.decode(audio=0):
                for packet in stream.encode(frame):
                    target.mux(packet)
            for packet in stream.encode(None):
                target.mux(packet)
        return output.getvalue()

    data = encode("flac", "flac")
    if len(data) < 24_000_000:
        return data, "consultation.flac", "audio/flac"
    data = encode("libmp3lame", "mp3")
    if len(data) >= 24_000_000:
        raise HTTPException(
            400, "음성 변환 크기를 확인해 주세요. (AUDIO_ENCODING_SIZE)"
        )
    return data, "consultation.mp3", "audio/mpeg"


def prepare_audio(wav_bytes, profile="balanced"):
    if profile not in PROFILES:
        raise HTTPException(400, "음성 보정 설정을 확인해 주세요. (AUDIO_PROFILE)")
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
            raise HTTPException(400, "내부 음원 형식이 다릅니다. (AUDIO_PCM)")
        x = (
            np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32)
            / 32768
        )
    if not len(x):
        raise HTTPException(400, "음성 데이터가 비어 있습니다. (AUDIO_EMPTY)")
    peak = float(np.max(np.abs(x)))
    rms = float(np.sqrt(np.mean(x * x)))
    if peak < 1e-6:
        raise HTTPException(
            400,
            "녹음에 소리가 없습니다. 마이크와 입력 장치를 확인해 주세요. (AUDIO_SILENCE)",
        )
    warnings = []
    if db(rms) < -40:
        warnings.append(
            "입력 소리가 작습니다. 마이크를 대화자 가까이에 두고 입력 음량을 확인하세요."
        )
    clipped = float(np.mean(np.abs(x) >= 0.995))
    if clipped > 0.005:
        warnings.append(
            "입력에서 소리 포화가 감지됐습니다. 마이크 입력 음량을 낮춰 보세요."
        )
    gain_db = 0.0
    limited_percent = 0.0
    if profile != "original":
        # Remove low-frequency rumble, retain all time positions and pauses.
        sos = signal.butter(2, 65, btype="highpass", fs=RATE, output="sos")
        x = signal.sosfilt(sos, x).astype(np.float32)
        if profile == "noise" and len(x) >= 512:
            x = gentle_noise_reduction(x)
            warnings.append(
                "약한 잡음 완화를 적용했습니다. 옆자리 말소리를 분리하는 기능은 아닙니다."
            )
        # Use louder 100ms frames rather than overall silence to avoid over-amplification.
        n = len(x) // 1600
        levels = (
            np.sqrt(np.mean(x[: n * 1600].reshape(n, 1600) ** 2, axis=1))
            if n
            else np.array([np.sqrt(np.mean(x * x))])
        )
        active = max(float(np.percentile(levels, 90)), 1e-10)
        factor = max(1.0, min(10 ** (12 / 20), 10 ** (-24 / 20) / active))
        x *= factor
        # A single tap/impact must not stop amplification of the quiet conversation.
        # Smoothly limit only loud peaks; no hard clipping and no time-domain deletion.
        magnitude = np.abs(x)
        loud = magnitude > 0.85
        limited_percent = float(np.mean(loud) * 100)
        x[loud] = np.sign(x[loud]) * (
            0.85 + 0.13 * np.tanh((magnitude[loud] - 0.85) / 0.13)
        )
        gain_db = db(factor)
    return (wav_bytes if profile == "original" else to_wav(x)), {
        "profile": profile,
        "duration_seconds": round(len(x) / RATE, 2),
        "input_rms_dbfs": round(db(rms), 1),
        "input_peak_dbfs": round(db(peak), 1),
        "gain_db": round(gain_db, 1),
        "limited_percent": round(limited_percent, 4),
        "clipped_percent": round(clipped * 100, 2),
        "warnings": warnings,
    }
