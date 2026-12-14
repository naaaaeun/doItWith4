import json
import os
import tempfile
import unittest
from unittest.mock import patch, AsyncMock
from fastapi import HTTPException
from fastapi.testclient import TestClient
from access import current_user, reserve_api_call
from app import app, checked_record, FIELDS
from refinement import (
    normalize_terms,
    refine_segments,
    refine_with_neighbors,
    omit_routine,
)


class RefinementTests(unittest.TestCase):
    def test_context_repairs_question_without_changing_payment_decision(self):
        question = "분할납부를 두 알 먹고 하게 되면 어떻게 되나요?"
        texts = [
            "일시납과 분할납부 중에 어떻게 하실까요?",
            question,
            "일시납으로 해 주세요.",
        ]
        rows = refine_with_neighbors(
            refine_segments([{"text": value} for value in texts])
        )
        self.assertEqual(rows[1]["text"], "분할납부하게 되면 어떻게 되나요?")
        self.assertEqual(rows[1]["original_text"], question)
        self.assertTrue(rows[1]["term_changes"])
        self.assertEqual(rows[2]["text"], texts[2])

    def test_context_requires_support_and_leaves_different_valid_term(self):
        question = "약을 두 알 먹고 하게 되면 어떻게 되나요?"
        lone = refine_with_neighbors(refine_segments([{"text": question}]))
        self.assertEqual(lone[0]["text"], question)
        rows = refine_segments(
            [{"text": "분할납부 안내"}, {"text": "일시납부로 하겠습니다."}]
        )
        rows[1]["confidence"] = 0.3
        self.assertEqual(
            refine_with_neighbors(rows)[1]["text"], "일시납부로 하겠습니다."
        )

    def test_distorted_question_corrected_without_a_separate_neighbor_row(self):
        question = "분할납부를 두알 먹고 하게 되면 어떻게 되나요?"
        row = refine_with_neighbors(refine_segments([{"text": question}]))[0]
        self.assertEqual(row["text"], "분할납부하게 되면 어떻게 되나요?")
        self.assertEqual(row["original_text"], question)

    def test_low_confidence_term_correction_uses_neighbor_without_changing_months(self):
        rows = refine_segments(
            [{"text": "분할납부 안내입니다."}, {"text": "분할납브는 12개월인가요?"}]
        )
        rows[1]["confidence"] = 0.55
        self.assertEqual(
            refine_with_neighbors(rows)[1]["text"], "분할납부는 12개월인가요?"
        )

    @staticmethod
    def rows(text):
        return [{"id": 0, "speaker": "화자 2", "start": 0, "end": 9, "text": text}]

    def test_requested_domain_typos_with_context(self):
        text, changes = normalize_terms(
            "농화민 지원이고 경영차 있습니다.", "농사와 경작 상담"
        )
        self.assertEqual(text, "농어민 지원이고 경영체 있습니다.")
        self.assertEqual(len(changes), 2)

    def test_gyeongryeonche_registration_correction(self):
        text, changes = normalize_terms("경련체 등록하셨나요?")
        self.assertEqual(text, "경영체 등록하셨나요?")
        self.assertEqual(changes, [{"from": "경련체", "to": "경영체"}])
        self.assertEqual(normalize_terms("경련체"), ("경련체", []))

    def test_ambiguous_word_outside_domain_not_changed(self):
        text, changes = normalize_terms("이 경영차를 처분합니다.", "차량 상담")
        self.assertEqual(text, "이 경영차를 처분합니다.")
        self.assertEqual(changes, [])

    def test_refinement_keeps_speaker_time_and_original(self):
        old = "경영차가 있으시고 농사도 지으시는 거죠. 안내해 드리겠습니다."
        new = old.replace("경영차", "경영체")
        rows = refine_segments(self.rows(old), new)
        self.assertEqual(rows[0]["text"], new)
        self.assertEqual(rows[0]["speaker"], "화자 2")
        self.assertEqual(rows[0]["start"], 0)
        self.assertEqual(rows[0]["end"], 9)
        self.assertEqual(rows[0]["original_text"], old)

    def test_numeric_change_is_not_auto_accepted(self):
        old = "한 달에 지원금을 5만 350원 드릴 수 있어요. 확인해 주세요."
        new = old.replace("5만 350원", "6만 350원")
        row = refine_segments(self.rows(old), new)[0]
        self.assertEqual(row["text"], old)
        self.assertTrue(row["review_reasons"])

    def test_negation_change_is_not_auto_accepted(self):
        old = "지금 소득은 따로 없으시고 농사를 지으시는 거죠. 안내해 드리겠습니다."
        new = old.replace("없으시고", "있으시고")
        row = refine_segments(self.rows(old), new)[0]
        self.assertEqual(row["text"], old)
        self.assertTrue(row["review_reasons"])

    def test_new_narrative_not_inserted(self):
        old = "안내해 드리겠습니다."
        new = "안내해 드리겠습니다. 지원 자격이 확정되어 지급 완료했습니다."
        row = refine_segments(self.rows(old), new)[0]
        self.assertEqual(row["text"], old)

    def test_ambiguous_phrase_is_flagged_not_invented(self):
        row = refine_segments(self.rows("농사를 지으시면 보물지원이 됩니다."))[0]
        self.assertIn("보물지원", row["text"])
        self.assertTrue(row["review_reasons"])

    def test_routine_id_request_omitted_but_exception_kept(self):
        self.assertEqual(
            omit_routine("신분증 요청, 농어민 지원 안내"), "농어민 지원 안내"
        )
        self.assertEqual(
            omit_routine("신분증 미지참으로 접수 보류"), "신분증 미지참으로 접수 보류"
        )
        self.assertEqual(omit_routine("신분증 확인 여부", True), "")

    def test_routine_removal_does_not_change_numeric_commas(self):
        self.assertEqual(
            omit_routine("신분증 요청, 지원금 50,350원 안내"), "지원금 50,350원 안내"
        )

    def test_absence_wording_not_world_fact(self):
        source = "화자 1: 보험료 납부 안내드립니다."
        record = {k: "확인 필요" for k in FIELDS}
        record["follow_up"] = "추가 일정 언급 없음"
        record["uncertainties"] = "추가 확인사항 언급 없음"
        record, evidence, warnings = checked_record(
            {"record": record, "evidence": {k: [] for k in FIELDS}}, source, ""
        )
        self.assertEqual(record["follow_up"], "추가 일정 언급 없음")
        self.assertFalse(warnings)

    def test_summary_prompt_omits_routine_identity_requests(self):
        record = {k: "확인 필요" for k in FIELDS}
        record["action"] = "신분증 요청, 농어민 지원 안내"
        record["uncertainties"] = "신분증 확인 여부"
        result = {
            "record": record,
            "evidence": {
                k: ["S1"] if k in {"action", "uncertainties"} else [] for k in FIELDS
            },
        }
        mock = {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps({**result, "classifications": []})
                    },
                }
            ]
        }
        with patch("app.api_call", new_callable=AsyncMock, return_value=mock) as paid:
            r = TestClient(app).post(
                "/api/summary",
                json={
                    "transcript": "화자 1: 신분증 요청 후 농어민 지원 안내",
                    "reviewed": True,
                },
            )
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["record"]["action"], "농어민 지원 안내")
        self.assertNotIn("신분증 확인 여부", r.json()["line"])
        self.assertIn("신분증 미지참", paid.call_args.args[0]["messages"][0]["content"])

    def test_asr_refinement_failure_keeps_diarization_with_notice(self):
        from test_audio_v12 import tone

        response = {
            "segments": [
                {
                    "speaker": "A",
                    "text": "농사를 지으시면 농화민 지원입니다.",
                    "start": 0,
                    "end": 1,
                }
            ]
        }
        with (
            patch.dict(
                os.environ,
                {"ASR_PROVIDER": "openai", "OPENAI_API_KEY": "unit-test-placeholder"},
            ),
            patch("app.reserve_api_call") as quota,
            patch(
                "app.transcription_call",
                new_callable=AsyncMock,
                side_effect=[response, HTTPException(502, "test failure")],
            ) as paid,
        ):
            result = TestClient(app).post(
                "/api/transcribe",
                content=tone(),
                headers={"x-consent": "true", "x-audio-extension": ".webm"},
            )
        self.assertEqual(result.status_code, 200)
        self.assertIn("농어민", result.json()["transcript"])
        self.assertIn("완료하지 못해", result.json()["warning"])
        self.assertEqual(paid.await_count, 2)
        quota.assert_called_once_with(2)


class AtomicBudgetTests(unittest.TestCase):
    def test_two_call_reservation_is_atomic(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                os.environ,
                {
                    "USAGE_DB_PATH": tmp + "/usage.db",
                    "DAILY_API_LIMIT": "3",
                    "USER_DAILY_API_LIMIT": "3",
                    "USER_MINUTE_API_LIMIT": "3",
                },
            ),
        ):
            token = current_user.set("trial-test")
            try:
                reserve_api_call(2)
                with self.assertRaises(HTTPException):
                    reserve_api_call(2)
                reserve_api_call(1)
                with self.assertRaises(HTTPException):
                    reserve_api_call(1)
            finally:
                current_user.reset(token)
