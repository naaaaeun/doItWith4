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

    def test_failed_role_api_preserves_opening_request_selection(self):
        texts = [
            "하십시오.",
            "안녕하세요. 안녕하세요. 어떤 것 때문에 오셨어요? 제가 11월부터 회사를 그만뒀는데 국민연금 있잖아요.",
            "계속 납입하려 하는데 제가 경영체가 있거든요. 그래서 자동이체를 하고 싶어요.",
            "일단 신분증 한번 주시겠어요. 자녀한테 연락을 해야 되는데요.",
            "이번 11월 보험료부터 납부 희망하시는 걸까요?",
        ]
        raw = {"segments": [{**RESULT["segments"][0], "text": text} for text in texts]}
        with (
            patch.dict(os.environ, ENV),
            patch("app.reserve_api_call"),
            patch("clova_speech.recognize", new_callable=AsyncMock, return_value=raw),
            patch("app.api_call", new_callable=AsyncMock, side_effect=TimeoutError),
        ):
            response = TestClient(app).post(
                "/api/transcribe",
                headers={"X-Consent": "true", "X-Audio-Extension": ".wav"},
                content=wav(),
            )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertTrue(data["partial_selection"])
        self.assertEqual(data["classification_status"], "timeout")
        self.assertEqual(
            [
                (row["speaker"], row["text"])
                for row in data["segments"]
                if row["primary_selected"]
            ],
            [
                ("직원", "어떤 것 때문에 오셨어요?"),
                ("민원인", "그래서 자동이체를 하고 싶어요."),
            ],
        )
        self.assertIn("자녀한테 연락을", data["transcript"])

    def test_failed_role_api_keeps_farm_support_flow_through_interruption(self):
        from clova_speech import select_opening_exchange, sentence_candidates

        transcript = """
1|하십시오.
1|안녕하세요. 안녕하세요. 어떤 것 때문에 오셨어요? 제가 11월 달부터 회사를 그만뒀는데 네 국민연금 있잖아요.
1|계속 납입하려 하는데 제가 경영체가 있거든요. 그래서 자동이체를 하고 싶어요.
2|일단 신분증 한번 주시겠어요. 근데 이제 다른 분한테 연락을 할 수가 없어 가지고 왜냐하면 시효가 5년이
2|지납부면은 아예 그냥 끝나버리거든요. 저희가 자녀한테라도 저희가 안내를 해야 되는데 그랬는데 이제 문제는 또 전에 보니까 또
3|요양원 올해 10월까지 일을 하셨고 이번 11월 보험료부터 납부 희망하시는 걸까요? 네 지금 소득은 따로 없으시고요. 아무것도 없어요. 아무것도 없으시고
3|뭐 농사 짓는다거나 그런 것도 없고요.
2|안 된 거 있잖아요. 상환하시면서 그게 2024년 5월달 연금인 것 같고
3|농사 지으시는 거 아니에요? 예 이거 경영체 있으신 것 같은데 예약
1|경영체는 있어요.
3|있지요? 네 지금도 경작을 하시는 거죠? 저희 농사 지으시면은 회사 안 다니는 기간에는 보험료 지원이 되거든요. 농업인으로 해서 그거 같이 해 드릴게요.
3|걸어드릴 거예요.
2|이체 되는 날이 말일 날 시겠어요? 10일 날
2|날짜 2026년 11월 30일 맨 밑에 날짜 맨 밑에 님 맞으세요
2|그전에 연금 신청하시고 안심 계좌 개설하고 알려주시고 이 계좌 확인을 전화드렸거든요. 계좌
4|퇴사를 하셨으니까
2|일단 보류는 계속될 거예요.
5|샘 일단 저희가 지금 농민으로 한 달에 지원금
3|요금을 최대로 드릴 수 있는 게 5350원이거든요. 그럼 이거를 최대로 받으시려고 하면 선생님도 이만큼을 납부를 하셔야 돼요.
3|그렇게 되면 총 보험료는 한 달에 한 10만 원가량 되는데 이렇게 납부하시겠어요? 그럼 5만 원 내고 5만 원 지원받는 걸로 접수할게요.
2|1개당 못 받으신 거다. 그죠? 18일 맨 밑에 날짜
6|4시 5시 전에는 알려주셔야 되세요. 6시 되면 저희 업무 마감이거든요.
2|알겠어요. 그러면 어차피 아저씨가 2024년도에 돌아가셨기 때문에 이게 지금 2년 거의 됐지 않습니까? 아.
"""
        rows = [
            {"speaker": "화자 " + speaker, "text": text}
            for speaker, text in (
                line.split("|", 1) for line in transcript.strip().splitlines()
            )
        ]
        candidates = sentence_candidates(rows)
        self.assertEqual((len(rows), len(candidates)), (23, 46))
        result = select_opening_exchange(candidates)
        selected = "\n".join(
            f"{row['speaker']}: {row['text']}"
            for row in result
            if row["primary_selected"]
        )
        self.assertEqual(len(selected.splitlines()), 16)
        for expected in (
            "직원: 어떤 것 때문에 오셨어요?",
            "민원인: 그래서 자동이체를 하고 싶어요.",
            "11월 보험료부터 납부 희망하시는 걸까요?",
            "민원인: 경영체는 있어요.",
            "보험료 지원이 되거든요.",
            "직원: 그렇게 되면 총 보험료는 한 달에 한 10만 원가량",
            "직원: 그럼 5만 원 내고 5만 원 지원받는 걸로 접수할게요.",
        ):
            self.assertIn(expected, selected)
        for excluded in ("자녀한테", "안심 계좌", "돌아가셨기", "2026년 11월 30일"):
            self.assertNotIn(excluded, selected)
        self.assertEqual(
            [row["text"] for row in result], [row["text"] for row in candidates]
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
