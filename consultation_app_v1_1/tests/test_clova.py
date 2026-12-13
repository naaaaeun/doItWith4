import json
import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app import app
from clova_speech import apply_turns, recognize, convert_segments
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

    def test_original_label_survives_unedited_speaker_metadata(self):
        row = RESULT["segments"][0]
        converted, _ = convert_segments(
            {
                "segments": [
                    row,
                    {**row, "diarization": {"label": "2"}},
                    {
                        **row,
                        "speaker": {"label": "3", "edited": True},
                        "diarization": {"label": "2"},
                    },
                ]
            }
        )
        self.assertEqual([r["speaker"] for r in converted["segments"]], ["1", "2", "3"])


class ClovaFlowTests(unittest.TestCase):
    def test_one_detected_speaker_gets_automatic_contextual_split(self):
        text = "무슨 일로 오셨어요? 노령연금 신청하러 왔어요."
        raw = {"segments": [{**RESULT["segments"][0], "text": text}]}
        proposal = {
            "turns": [
                {"row": 0, "speaker": "A", "switches": []},
                {"row": 1, "speaker": "B", "switches": []},
            ]
        }
        reply = {
            "choices": [
                {"finish_reason": "stop", "message": {"content": json.dumps(proposal)}}
            ]
        }
        with (
            patch.dict(os.environ, ENV),
            patch("app.reserve_api_call"),
            patch("clova_speech.recognize", new_callable=AsyncMock, return_value=raw),
            patch(
                "app.api_call", new_callable=AsyncMock, return_value=reply
            ) as fallback,
        ):
            response = TestClient(app).post(
                "/api/transcribe",
                headers={"X-Consent": "true", "X-Audio-Extension": ".wav"},
                content=wav(),
            )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(
            [row["speaker"] for row in data["segments"]], ["화자 A", "화자 B"]
        )
        self.assertEqual(" ".join(row["text"] for row in data["segments"]), text)
        self.assertEqual(data["api_calls_reserved"], 2)
        fallback.assert_awaited_once()
        sent = fallback.call_args.args[0]
        self.assertEqual(
            json.loads(sent["messages"][1]["content"]),
            ["무슨 일로 오셨어요?", "노령연금 신청하러 왔어요."],
        )

    def test_partial_refinement_keeps_unassigned_clova_labels(self):
        segments = [
            {"id": i, "text": f"발언 {i}", "speaker": "화자 1"} for i in range(7)
        ]
        segments[6]["speaker"] = "화자 불명"
        proposal = {
            "turns": [
                {"row": 0, "speaker": "A", "switches": []},
                {"row": 1, "speaker": "B", "switches": []},
                {"row": 2, "speaker": "A", "switches": []},
                {
                    "row": 3,
                    "speaker": "B",
                    "switches": [{"speaker": "A", "anchor": "원문에 없는 구절"}],
                },
            ]
        }
        refined = apply_turns(segments, proposal)
        self.assertEqual(
            [row["speaker"] for row in refined[:3]], ["화자 A", "화자 B", "화자 A"]
        )
        self.assertEqual(
            refined[3:],
            [{**row, "speaker_unassigned": True} for row in segments[3:]],
        )
        self.assertEqual(
            [row["text"] for row in refined], [row["text"] for row in segments]
        )

    def test_contextual_split_rejects_dropped_or_changed_words(self):
        segments = [{"text": "접수했나요? 아직입니다."}]
        proposal = {
            "turns": [
                {
                    "row": 0,
                    "speaker": "A",
                    "switches": [
                        {"speaker": "B", "anchor": "완료했습니다."},
                    ],
                }
            ]
        }
        self.assertIs(apply_turns(segments, proposal), segments)

    def test_background_requires_distinct_role_and_keeps_original_words(self):
        rows = [
            {"speaker": "화자 1", "text": "추납하러 오셨나요?"},
            {"speaker": "화자 1", "text": "네, 신청할게요."},
            {"speaker": "화자 2", "text": "저쪽 회의실 예약했어요."},
            {"speaker": "화자 1", "text": "월 보험료를 확인해 드릴게요."},
        ]
        response = {
            "turns": [
                {"row": index, "speaker": label, "switches": []}
                for index, label in enumerate("ABCA")
            ],
            "roles": {"A": "직원", "B": "민원인"},
            "background": [2, 3],
        }
        refined = apply_turns(rows, response, preserve_unmapped=True)
        self.assertEqual(
            [row["text"] for row in refined], [row["text"] for row in rows]
        )
        self.assertEqual(
            [row["speaker"] for row in refined], ["직원", "민원인", "화자 C", "직원"]
        )
        self.assertEqual(
            [row["id"] for row in refined if row.get("background_candidate")], [2]
        )

    def test_clova_route_masks_and_flags_without_openai_audio(self):
        with (
            patch.dict(os.environ, ENV),
            patch("app.reserve_api_call") as quota,
            patch(
                "clova_speech.recognize", new_callable=AsyncMock, return_value=RESULT
            ) as clova,
            patch("app.transcription_call", new_callable=AsyncMock) as openai,
            patch("app.api_call", new_callable=AsyncMock, side_effect=TimeoutError),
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
