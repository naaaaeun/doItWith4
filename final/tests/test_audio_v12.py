import asyncio
import io
import os
import unittest
import wave
from unittest.mock import AsyncMock, patch
import httpx
import numpy as np
from fastapi import HTTPException
from fastapi.testclient import TestClient
from audio_processing import RATE, prepare_audio, to_wav
from app import app, transcription_call


def read_pcm(data):
    with wave.open(io.BytesIO(data)) as w:
        return (
            np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(float)
            / 32768
        )


def tone(level=0.003, hz=400, seconds=2):
    t = np.arange(int(seconds * RATE)) / RATE
    return to_wav(level * np.sin(2 * np.pi * hz * t))


class AudioQualityTests(unittest.TestCase):
    def test_quiet_signal_gain_capped_and_duration_preserved(self):
        source = tone()
        result, info = prepare_audio(source)
        x = read_pcm(result)
        self.assertEqual(len(x), len(read_pcm(source)))
        self.assertGreater(info["gain_db"], 0)
        self.assertLessEqual(info["gain_db"], 12.01)
        self.assertLess(float(np.max(np.abs(x))), 0.99)
        self.assertGreater(
            np.sqrt(np.mean(x * x)), np.sqrt(np.mean(read_pcm(source) ** 2))
        )
        self.assertTrue(info["warnings"])

    def test_one_loud_impact_does_not_suppress_quiet_speech_gain(self):
        x = read_pcm(tone(0.003))
        x[100] = 0.99
        out, info = prepare_audio(to_wav(x), "balanced")
        y = read_pcm(out)
        self.assertGreater(info["gain_db"], 10)
        self.assertLessEqual(np.max(np.abs(y)), 0.981)
        self.assertGreater(
            np.sqrt(np.mean(y[1600:] ** 2)), np.sqrt(np.mean(x[1600:] ** 2)) * 3
        )
        self.assertGreater(info["limited_percent"], 0)

    def test_hum_attenuated_without_time_cropping(self):
        source = tone(0.1, 25)
        raw, _ = prepare_audio(source, "original")
        out, _ = prepare_audio(source, "balanced")
        # Account for allowed gain: the 25Hz component is attenuated by the HPF.
        self.assertEqual(len(read_pcm(raw)), len(read_pcm(out)))
        y = read_pcm(out)[1600:]
        x = read_pcm(raw)[1600:]
        self.assertLess(np.sqrt(np.mean(y * y)), np.sqrt(np.mean(x * x)) * 0.7)

    def test_original_is_bit_identical(self):
        source = tone(0.3)
        result, info = prepare_audio(source, "original")
        self.assertEqual(result, source)
        self.assertEqual(info["gain_db"], 0)

    def test_silence_blocks_paid_api(self):
        with (
            patch.dict(os.environ, {"ASR_PROVIDER": "openai"}),
            patch("app.transcription_call", new_callable=AsyncMock) as paid,
        ):
            r = TestClient(app).post(
                "/api/transcribe",
                content=to_wav(np.zeros(16000)),
                headers={
                    "x-consent": "true",
                    "x-audio-extension": ".wav",
                    "x-transcription-mode": "text",
                },
            )
        self.assertEqual(r.status_code, 400)
        self.assertIn("AUDIO_SILENCE", r.json()["detail"])
        paid.assert_not_called()

    def test_noise_profile_finite_same_length_and_peak_safe(self):
        rng = np.random.default_rng(123)
        x = 0.02 * rng.normal(size=RATE * 2) + 0.08 * np.sin(
            2 * np.pi * 350 * np.arange(RATE * 2) / RATE
        )
        result, info = prepare_audio(to_wav(x), "noise")
        y = read_pcm(result)
        self.assertTrue(np.all(np.isfinite(y)))
        self.assertEqual(len(y), len(x))
        self.assertLessEqual(float(np.max(np.abs(y))), 0.981)
        self.assertTrue(info["warnings"])

    def test_no_nonzero_segment_removed(self):
        x = np.zeros(RATE * 3)
        x[RATE : 2 * RATE] = read_pcm(tone(0.004, seconds=1))
        out, _ = prepare_audio(to_wav(x), "balanced")
        self.assertEqual(len(read_pcm(out)), len(x))
        self.assertGreater(np.max(np.abs(read_pcm(out)[RATE : 2 * RATE])), 0)

    def test_clipping_warning(self):
        _, info = prepare_audio(to_wav(np.tile([1.0, -1.0], 16000)))
        self.assertGreater(info["clipped_percent"], 90)
        self.assertTrue(any("포화" in x for x in info["warnings"]))

    def test_profile_is_server_controlled(self):
        response = {
            "segments": [{"speaker": "A", "text": "안내합니다.", "start": 0, "end": 1}]
        }
        with (
            patch.dict(
                os.environ,
                {"ASR_PROVIDER": "openai", "OPENAI_API_KEY": "unit-test-placeholder"},
            ),
            patch("app.reserve_api_call"),
            patch(
                "app.transcription_call",
                new_callable=AsyncMock,
                side_effect=[response, {"text": "안내합니다."}],
            ) as paid,
        ):
            r = TestClient(app).post(
                "/api/transcribe",
                content=tone(),
                headers={
                    "x-consent": "true",
                    "x-audio-extension": ".wav",
                    "x-audio-profile": "arbitrary-client-choice",
                },
            )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["audio_quality"]["profile"], "balanced")
        self.assertEqual(paid.await_count, 2)


class TranscriptionContractTests(unittest.TestCase):
    def test_verbatim_response_not_rewritten_or_given_fake_speaker(self):
        original = "1970년 2월 3일은 아니고요.\n41개월 납부 안 했어요."
        diarized = {
            "segments": [
                {"speaker": str(i), "text": line, "start": i, "end": i + 0.5}
                for i, line in enumerate(original.splitlines())
            ]
        }
        with (
            patch.dict(
                os.environ,
                {"ASR_PROVIDER": "openai", "OPENAI_API_KEY": "unit-test-placeholder"},
            ),
            patch("app.reserve_api_call"),
            patch(
                "app.transcription_call",
                new_callable=AsyncMock,
                side_effect=[diarized, {"text": original}],
            ) as paid,
            patch("app.api_call", new_callable=AsyncMock) as summary,
        ):
            r = TestClient(app).post(
                "/api/transcribe",
                content=tone(),
                headers={"x-consent": "true", "x-audio-extension": ".wav"},
            )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(
            [s["text"] for s in r.json()["segments"]], original.splitlines()
        )
        self.assertIn("audio_quality", r.json())
        self.assertEqual(paid.await_count, 2)
        summary.assert_not_called()

    def test_current_model_multipart_contract_and_single_quota(self):
        self._request_contract("gpt-transcribe")

    def test_explicit_legacy_model_uses_singular_language(self):
        self._request_contract("gpt-4o-transcribe")

    def _request_contract(self, model):
        client = AsyncMock()
        client.post.return_value = httpx.Response(200, json={"text": "안내"})
        cm = AsyncMock()
        cm.__aenter__.return_value = client
        with (
            patch.dict(
                os.environ,
                {"OPENAI_API_KEY": "test-not-real", "TRANSCRIBE_MODEL": model},
            ),
            patch("app.httpx.AsyncClient", return_value=cm),
            patch("app.reserve_api_call") as quota,
        ):
            result = asyncio.run(transcription_call(tone()))
        self.assertEqual(result["text"], "안내")
        quota.assert_called_once()
        client.post.assert_awaited_once()
        args, kwargs = client.post.call_args
        self.assertTrue(args[0].endswith("/audio/transcriptions"))
        fields = {key: value[1] for key, value in kwargs["files"] if key != "file"}
        self.assertEqual(fields["model"], model)
        if model == "gpt-transcribe":
            self.assertEqual(fields["languages[]"], "ko")
            self.assertNotIn("language", fields)
        else:
            self.assertEqual(fields["language"], "ko")
            self.assertNotIn("languages[]", fields)
        file = kwargs["files"][0][1]
        self.assertEqual(file[1][:4], b"RIFF")
        self.assertEqual(file[2], "audio/wav")

    def test_no_automatic_retry_or_model_fallback(self):
        client = AsyncMock()
        client.post.return_value = httpx.Response(404, json={"error": "not available"})
        cm = AsyncMock()
        cm.__aenter__.return_value = client
        with (
            patch.dict(
                os.environ,
                {
                    "OPENAI_API_KEY": "test-not-real",
                    "TRANSCRIBE_MODEL": "gpt-transcribe",
                },
            ),
            patch("app.httpx.AsyncClient", return_value=cm),
            patch("app.reserve_api_call") as quota,
        ):
            with self.assertRaises(HTTPException):
                asyncio.run(transcription_call(tone()))
        quota.assert_called_once()
        client.post.assert_awaited_once()

    def test_chat_audio_model_config_rejected_without_quota(self):
        with (
            patch.dict(
                os.environ,
                {
                    "OPENAI_API_KEY": "test-not-real",
                    "TRANSCRIBE_MODEL": "gpt-audio-1.5",
                },
            ),
            patch("app.reserve_api_call") as quota,
        ):
            with self.assertRaises(HTTPException):
                asyncio.run(transcription_call(tone()))
        quota.assert_not_called()
