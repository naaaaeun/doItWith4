import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app import app
from clova_speech import recognize, convert_segments
from test_diarization import wav

ENV = {
    "ASR_PROVIDER": "clova",
    "CLOVA_INVOKE_URL": "https://clovaspeech-gw.ncloud.com/external/v1/123/fixture",
    "CLOVA_SECRET_KEY": "fixture-key",
    "OPENAI_API_KEY": "fixture-openai",
}
RESULT = {
    "result": "COMPLETED",
    "segments": [
        {
            "start": 0,
            "end": 100,
            "text": "농어민 지원",
            "speaker": {"label": "1"},
            "confidence": 0.95,
        },
        {
            "start": 100,
            "end": 200,
            "text": "전화번호 010-1234-5678",
            "diarization": {"label": "2"},
            "confidence": 0.55,
        },
    ],
}


class ClovaTests(unittest.IsolatedAsyncioTestCase):
    async def test_documented_multipart_request(self):
        client = AsyncMock()
        client.__aenter__.return_value = client
        client.post.return_value = httpx.Response(200, json=RESULT)
        with (
            patch.dict(os.environ, ENV),
            patch("clova_speech.httpx.AsyncClient", return_value=client) as factory,
        ):
            self.assertEqual(await recognize(b"fixture"), RESULT)
        self.assertFalse(factory.call_args.kwargs["follow_redirects"])
        url = client.post.call_args.args[0]
        self.assertTrue(url.endswith("/recognizer/upload"))
        files = client.post.call_args.kwargs["files"]
        self.assertEqual(files["media"][1], b"fixture")
        params = json.loads(files["params"][1])
        self.assertEqual(params["completion"], "sync")
        self.assertTrue(params["diarization"]["enable"])
        self.assertFalse(params["resultToObs"])
        self.assertIn("농어민", params["boostings"][0]["words"])

    async def test_invalid_destination_rejected_before_network(self):
        with (
            patch.dict(
                os.environ, {**ENV, "CLOVA_INVOKE_URL": "https://invalid.example/"}
            ),
            patch("clova_speech.httpx.AsyncClient") as network,
        ):
            with self.assertRaises(Exception):
                await recognize(b"fixture")
            network.assert_not_called()

    def test_time_and_speaker_conversion(self):
        converted, confidence = convert_segments(RESULT)
        self.assertEqual(converted["segments"][1]["end"], 0.2)
        self.assertEqual(converted["segments"][1]["speaker"], "2")
        self.assertEqual(confidence, [0.95, 0.55])


class ClovaFlowTests(unittest.TestCase):
    def test_clova_route_masks_and_flags_without_openai_audio(self):
        with (
            patch.dict(os.environ, ENV),
            patch("app.reserve_api_call") as quota,
            patch(
                "clova_speech.recognize", new_callable=AsyncMock, return_value=RESULT
            ) as clova,
            patch("app.transcription_call", new_callable=AsyncMock) as openai,
        ):
            response = TestClient(app).post(
                "/api/transcribe",
                headers={"X-Consent": "true", "X-Audio-Extension": ".wav"},
                content=wav(),
            )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["asr_provider"], "clova")
        self.assertEqual(data["api_calls_reserved"], 1)
        self.assertEqual(len(data["segments"]), 2)
        self.assertNotIn("010-1234-5678", response.text)
        self.assertTrue(data["segments"][1]["review_reasons"])
        quota.assert_called_once_with(1)
        clova.assert_awaited_once()
        openai.assert_not_called()

    def test_status_hides_credentials(self):
        with patch.dict(os.environ, ENV):
            response = TestClient(app).get("/api/status")
        self.assertTrue(response.json()["configured"])
        self.assertEqual(response.json()["asr_calls"], 1)
        self.assertNotIn(ENV["CLOVA_SECRET_KEY"], response.text)
        self.assertNotIn(ENV["CLOVA_INVOKE_URL"], response.text)
