import asyncio
import io
import os
import unittest
import wave
from unittest.mock import AsyncMock, patch
import httpx
import numpy as np
from fastapi.testclient import TestClient
from app import app, parse_segments, transcription_call, normalize_audio
from audio_processing import RATE, to_wav, prepare_audio, encode_for_api


def wav(seconds=3):
    return to_wav(
        0.01 * np.sin(2 * np.pi * 300 * np.arange(int(RATE * seconds)) / RATE)
    )


class DiarizationTests(unittest.TestCase):
    def test_seven_speakers_not_forced_to_two(self):
        source = {
            "segments": [
                {"speaker": str(i), "text": f"발언 {i}", "start": i, "end": i + 0.5}
                for i in range(7)
            ]
        }
        result = parse_segments(source, "speakers", "", 9)
        self.assertEqual(len(set(x["speaker"] for x in result)), 7)
        self.assertEqual(result[6]["speaker"], "화자 7")

    def test_same_speaker_keeps_id_even_when_turns_separated(self):
        source = {
            "segments": [
                {"speaker": s, "text": t, "start": i, "end": i + 0.5}
                for i, (s, t) in enumerate(
                    [("A", "안녕하세요"), ("B", "문의"), ("A", "안내")]
                )
            ]
        }
        out = parse_segments(source, "speakers", "", 4)
        self.assertEqual(out[0]["speaker"], out[2]["speaker"])
        self.assertNotEqual(out[0]["speaker"], out[1]["speaker"])

    def test_missing_speaker_remains_unknown(self):
        result = parse_segments(
            {"segments": [{"text": "발언", "start": 0, "end": 1}]}, "speakers", "", 2
        )
        self.assertEqual(result[0]["speaker"], "화자 불명")

    def test_invalid_or_nonfinite_times_rejected(self):
        for start, end in [
            (float("nan"), 1),
            (0, float("inf")),
            (-1, 0),
            (2, 1),
            (0, 99),
        ]:
            with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                parse_segments(
                    {
                        "segments": [
                            {"speaker": "A", "text": "안내", "start": start, "end": end}
                        ]
                    },
                    "speakers",
                    "",
                    3,
                )

    def test_mask_each_segment_before_return(self):
        result = parse_segments(
            {
                "segments": [
                    {
                        "speaker": "A",
                        "text": "홍길동 010-1234-5678",
                        "start": 0,
                        "end": 1,
                    }
                ]
            },
            "speakers",
            "홍길동",
            2,
        )
        self.assertNotIn("홍길동", result[0]["text"])
        self.assertNotIn("010-1234", result[0]["text"])

    def test_endpoint_preserves_segment_metadata_with_two_requests(self):
        response = {
            "segments": [
                {"speaker": "A", "text": "41개월은 아니고요.", "start": 0, "end": 1},
                {"speaker": "X", "text": "옆 창구입니다.", "start": 1, "end": 2},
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
                side_effect=[response, {"text": "41개월은 아니고요.\n옆 창구입니다."}],
            ) as paid,
        ):
            result = TestClient(app).post(
                "/api/transcribe",
                content=wav(),
                headers={"x-consent": "true", "x-audio-extension": ".webm"},
            )
        self.assertEqual(result.status_code, 200)
        self.assertEqual(len(result.json()["segments"]), 2)
        self.assertEqual(result.json()["segments"][0]["start"], 0)
        self.assertEqual([c.args[1] for c in paid.call_args_list], ["speakers", "text"])
        self.assertEqual(paid.await_count, 2)

    def test_diarization_request_has_no_prompt_or_fake_speaker_count(self):
        client = AsyncMock()
        client.post.return_value = httpx.Response(200, json={"segments": []})
        cm = AsyncMock()
        cm.__aenter__.return_value = client
        with (
            patch.dict(
                os.environ,
                {
                    "OPENAI_API_KEY": "test-only",
                    "DIARIZE_MODEL": "gpt-4o-transcribe-diarize",
                },
            ),
            patch("app.httpx.AsyncClient", return_value=cm),
            patch("app.reserve_api_call") as quota,
        ):
            asyncio.run(transcription_call(wav(), "speakers"))
        fields = {
            k: v[1] for k, v in client.post.call_args.kwargs["files"] if k != "file"
        }
        self.assertEqual(fields["response_format"], "diarized_json")
        self.assertEqual(fields["chunking_strategy"], "auto")
        for key in ["prompt", "keywords[]", "temperature", "num_speakers"]:
            self.assertNotIn(key, fields)
        quota.assert_called_once()
        client.post.assert_awaited_once()

    def test_ui_hides_developer_upload_and_omits_demo_and_json_download(self):
        html = TestClient(app).get("/").text
        for marker in ['id="demo"', 'id="download"']:
            self.assertNotIn(marker, html)
        for marker in [
            'id="devUpload" hidden',
            'id="keepAudio"',
            'id="segmentList"',
            "최대 15분",
            "v=1.5.3-clova-r3",
        ]:
            self.assertIn(marker, html)

    def test_fifteen_minutes_accepted_and_compressed_below_api_limit(self):
        source = to_wav(np.zeros(RATE * 900, dtype=np.float32))
        converted = normalize_audio(source)
        audio, name, mime = encode_for_api(converted)
        self.assertLess(len(audio), 24_000_000)
        self.assertTrue(name.endswith(".flac"))
        import av

        with av.open(io.BytesIO(audio)) as container:
            total = sum(frame.samples for frame in container.decode(audio=0))
        self.assertEqual(total, RATE * 900)

    def test_long_noise_processing_is_blocked_not_full_stft(self):
        import audio_processing

        original = audio_processing._noise_block
        with patch("audio_processing._noise_block", wraps=original) as block:
            out, info = prepare_audio(wav(65), "noise")
        self.assertEqual(block.call_count, 3)
        for call in block.call_args_list:
            self.assertLessEqual(len(call.args[0]), 31 * RATE)
        with wave.open(io.BytesIO(out)) as result:
            self.assertEqual(result.getnframes(), 65 * RATE)
