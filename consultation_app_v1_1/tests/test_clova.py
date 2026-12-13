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
    def test_retry_recovers_roles_after_first_pass_is_incomplete(self):
        text = "무슨 일로 오셨어요? 노령연금 신청하러 왔어요."
        raw = {"segments": [{**RESULT["segments"][0], "text": text}]}
        proposal = {
            "mode": "primary",
            "turns": [
                {"row": 0, "speaker": "A", "role": "직원", "switches": []},
                {"row": 1, "speaker": "B", "role": "민원인", "switches": []},
            ],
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
                "app.api_call",
                new_callable=AsyncMock,
                side_effect=[{"choices": []}, reply],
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
            [row["speaker"] for row in data["segments"]], ["직원", "민원인"]
        )
        self.assertEqual(" ".join(row["text"] for row in data["segments"]), text)
        self.assertEqual(data["api_calls_reserved"], 3)
        self.assertEqual(fallback.await_count, 2)
        sent = fallback.call_args.args[0]
        self.assertEqual(
            json.loads(sent["messages"][1]["content"]),
            ["무슨 일로 오셨어요?", "노령연금 신청하러 왔어요."],
        )

    def test_retry_cannot_replace_confirmed_role(self):
        from clova_speech import keep_classified_turns

        rows = [
            {"speaker": "직원", "dialogue_role": "직원", "text": "지금 접수할게요."},
            {"speaker": "화자 2", "dialogue_role": "review", "text": "네 감사합니다."},
        ]
        proposal = {
            "mode": "primary",
            "turns": [
                {"row": 0, "speaker": "B", "role": "background", "switches": []},
                {"row": 1, "speaker": "A", "role": "민원인", "switches": []},
            ],
        }
        refined = apply_turns(rows, keep_classified_turns(rows, proposal))
        self.assertEqual([row["speaker"] for row in refined], ["직원", "민원인"])
        self.assertTrue(all(row["primary_selected"] for row in refined))

    def test_two_consultations_with_shared_vocabulary(self):
        a_request = "추납하러 왔는데요."
        a_staff = "추납 최대 119개월까지 가능하고, 96,230원 기준입니다."
        a_end = "일시납으로 해주세요."
        b_request = "노령연금 받으려고 왔습니다."
        b_staff = "매월 약 125만 5천 원이고, 추가 납부하실 의사가 있으실까요?"
        b_end = "아니요. 그냥 지금 받을 수 있는 금액 그대로 받겠습니다."
        unclear = "[겹침] 네… 잠시…"
        cases = [
            (
                "추납이 먼저 시작",
                [a_request, b_request, a_staff, b_staff, b_end, a_end],
                ["민원인", "background", "직원", "background", "background", "민원인"],
                [a_request, a_staff, a_end],
            ),
            (
                "노령연금이 먼저 시작",
                [b_request, a_request, b_staff, a_staff, a_end, b_end],
                ["민원인", "background", "직원", "background", "background", "민원인"],
                [b_request, b_staff, b_end],
            ),
            (
                "잡음과 답변 공백",
                [a_request, unclear, b_request, a_staff, b_staff, unclear, a_end],
                [
                    "민원인",
                    "review",
                    "background",
                    "직원",
                    "background",
                    "review",
                    "민원인",
                ],
                [a_request, a_staff, a_end],
            ),
        ]
        for title, texts, roles, expected in cases:
            with self.subTest(title=title):
                rows = [{"speaker": "화자 1", "text": value} for value in texts]
                result = apply_turns(
                    rows,
                    {
                        "mode": "primary",
                        "ambiguous": False,
                        "turns": [
                            {"row": index, "speaker": "A", "role": role, "switches": []}
                            for index, role in enumerate(roles)
                        ],
                    },
                )
                self.assertEqual(
                    [row["text"] for row in result if row["primary_selected"]],
                    expected,
                )
                self.assertEqual([row["text"] for row in result], texts)

    def test_same_row_can_split_two_consultations_and_ambiguous_target_is_rejected(
        self,
    ):
        rows = [
            {"speaker": "화자 1", "text": "추납하러 왔는데요."},
            {
                "speaker": "화자 1",
                "text": "119개월 가능합니다. 노령연금 받으려고 왔습니다.",
            },
        ]
        model = {
            "mode": "primary",
            "ambiguous": False,
            "turns": [
                {"row": 0, "speaker": "A", "role": "민원인", "switches": []},
                {
                    "row": 1,
                    "speaker": "A",
                    "role": "직원",
                    "switches": [
                        {
                            "anchor": "노령연금 받으려고",
                            "speaker": "A",
                            "role": "background",
                        }
                    ],
                },
            ],
        }
        refined = apply_turns(rows, model)
        self.assertEqual(
            [row["primary_selected"] for row in refined], [True, True, False]
        )
        self.assertEqual(refined[2]["text"], "노령연금 받으려고 왔습니다.")
        self.assertIs(apply_turns(rows, {**model, "ambiguous": True}), rows)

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

    def test_primary_selection_recovers_main_despite_conflicting_speaker_hints(self):
        rows = [
            {"speaker": "화자 1", "text": "계속 납입하려는데 자동이체를 하고 싶어요."},
            {"speaker": "화자 1", "text": "저희가 자녀한테라도 연락을 해야 돼요."},
            {"speaker": "화자 1", "text": "네 지금 소득은 따로 없으시고요."},
            {"speaker": "화자 2", "text": "농사를 지으시면 보험료 지원이 되거든요."},
            {"speaker": "화자 3", "text": "그렇게 되면 한 달에 한 10만 원가량 됩니다."},
            {"speaker": "화자 3", "text": "5만 원 지원받는 걸로 접수할게요."},
        ]
        result = apply_turns(
            rows,
            {
                "mode": "primary",
                "turns": [
                    {"row": 0, "speaker": "A", "role": "민원인", "switches": []},
                    {"row": 1, "speaker": "A", "role": "background", "switches": []},
                    {
                        "row": 2,
                        "speaker": "A",
                        "role": "민원인",
                        "switches": [
                            {"anchor": "지금 소득은", "speaker": "A", "role": "직원"}
                        ],
                    },
                    {"row": 3, "speaker": "B", "role": "직원", "switches": []},
                    {"row": 4, "speaker": "C", "role": "직원", "switches": []},
                    {"row": 5, "speaker": "C", "role": "직원", "switches": []},
                ],
            },
        )
        self.assertEqual(result[2]["text"], "네")
        self.assertEqual(result[3]["text"], "지금 소득은 따로 없으시고요.")
        self.assertEqual(
            [row["speaker"] for row in result if row["primary_selected"]],
            ["민원인", "민원인", "직원", "직원", "직원", "직원"],
        )
        self.assertTrue(result[1]["background_candidate"])

    def test_primary_selection_keeps_counter_redirect_and_preserves_unclassified(self):
        rows = [
            {"speaker": "화자 1", "text": "연금 신청하러 왔어요."},
            {"speaker": "화자 1", "text": "그 사람들은 공짜로 준대요."},
            {
                "speaker": "화자 2",
                "text": "번호표 2번 뽑고 다른 창구에서 진행하셔야 해요.",
            },
        ]
        primary = {
            "mode": "primary",
            "turns": [
                {"row": 0, "speaker": "A", "role": "민원인", "switches": []},
                {"row": 2, "speaker": "B", "role": "직원", "switches": []},
            ],
        }
        result = apply_turns(rows, primary)
        self.assertEqual(
            [row["primary_selected"] for row in result], [True, False, True]
        )
        self.assertEqual(result[1]["text"], rows[1]["text"])
        self.assertEqual(result[1]["dialogue_role"], "review")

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
