import json
import unittest
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
from app import app, FIELDS, checked_record, source_rows

TEXT = "화자 A: 노령연금을 신청하려고요.\n화자 B: 일단 신분증 한 번 주시겠어요?\n화자 B: 농어민으로 해서 도와드릴게요.\n화자 B: 자동이체로 해드릴 거예요.\n화자 B: 금액과 연락 시각은 확인해 주세요."


def response():
    record = {k: "확인 필요" for k in FIELDS}
    record.update(
        request="연금 신청 문의",
        action="농어민 지원 및 자동이체 안내",
        category="연금·보험료 상담",
        uncertainties="금액과 연락 시각 확인",
    )
    evidence = {k: [] for k in FIELDS}
    evidence.update(
        request=["S1"], action=["S3", "S4"], category=["S1", "S3"], uncertainties=["S5"]
    )
    return {"record": record, "evidence": evidence}


class EvidenceSourceTests(unittest.TestCase):
    def test_compact_clauses_preserve_total_and_do_not_repeat_existing_decisions(self):
        from record_policy import concise_action, retain_explicit_details

        action = concise_action(
            "추납 최대 119개월 가능 안내, 납부 금액은 9만 6230원 곱하기 119개월로 약 1145만 원, "
            "9만 6230원 기준으로 추납 접수 결정, 일시납으로 신청"
        )
        record = {"request": "추납 신청", "action": action}
        evidence = {"action": []}
        sources = source_rows(
            "화자 2: 9만6230원 기준으로 추납 접수해 주세요.\n"
            "화자 2: 일시납으로 해 주세요."
        )
        retain_explicit_details(record, evidence, sources)
        self.assertEqual(record["action"], action)
        self.assertIn("예상 납부액 약 1145만 원 안내", action.splitlines())
        self.assertEqual(len(action.splitlines()), 4)
        self.assertNotIn("곱하기", action)

    def test_explicit_details_do_not_repeat_existing_decisions(self):
        from record_policy import retain_explicit_details

        original = "9만 6230원 기준으로 추납 신청하기로 결정함. 일시납으로 결정함."
        record = {"request": "추납 문의", "action": original}
        evidence = {"action": []}
        sources = source_rows(
            "화자 2: 9만6230원 기준으로 추납 접수해 주세요.\n"
            "화자 2: 일시납으로 해 주세요."
        )
        retain_explicit_details(record, evidence, sources)
        self.assertEqual(record["action"], original)

    def test_keeps_missing_deadline_without_repeating_paraphrased_decisions(self):
        from record_policy import retain_explicit_details

        original = "추납 기준으로 9만 6230원으로 접수하기로 결정, 일시납 신청 결정 후 가상계좌 안내"
        record = {"request": "추납 신청", "action": original}
        evidence = {"action": []}
        sources = source_rows(
            "화자 2: 9만6230원 기준으로 추납 접수해 주세요.\n"
            "화자 2: 일시납으로 해 주세요.\n"
            "화자 1: 문자로 가상계좌 보내 드릴 테니까 다음 달 말일 내로만 이체 처리해 주시면 됩니다."
        )
        retain_explicit_details(record, evidence, sources)
        self.assertEqual(record["action"], original + "\n다음 달 말일까지 납부 안내")
        self.assertEqual(evidence["action"], [sources["S3"]])

    def test_retains_final_fee_request_without_promoting_possible_duration(self):
        from record_policy import retain_explicit_details

        record = {"request": "추납 문의", "action": "최대 119개월 가능 안내"}
        evidence = {"action": []}
        sources = source_rows(
            "화자 1: 최대 119개월 가능합니다.\n"
            "화자 2: 그럼 96,230원 기준으로 추납 접수해 주세요."
        )
        retain_explicit_details(record, evidence, sources)
        self.assertIn("96,230원 기준 추납 신청 요청", record["action"])
        self.assertNotIn("119개월 기준 추납 신청", record["action"])
        self.assertEqual(evidence["action"], [sources["S2"]])

    def test_summary_recovers_stated_payment_details_omitted_by_model(self):
        transcript = (
            TEXT + "\n화자 A: 그럼 그냥 일시납으로 해 주세요."
            "\n화자 B: 문자로 가상계좌 보내 드릴 테니까 다음 달 말일까지 이체해 주세요."
            "\n화자 B: 예상연금액은 52만 원에서 72만 원으로 오르시는데요."
        )
        result = {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps({**response(), "classifications": []})
                    },
                }
            ]
        }
        with patch("app.api_call", new_callable=AsyncMock, return_value=result) as paid:
            r = TestClient(app).post(
                "/api/summary", json={"transcript": transcript, "reviewed": True}
            )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        for expected in (
            "일시납 선택",
            "가상계좌 발송 예정",
            "520,000원에서 720,000원",
        ):
            self.assertIn(expected, body["line"])
        self.assertNotIn("접수 완료", body["line"])
        self.assertIn(
            "화자 A: 그럼 그냥 일시납으로 해 주세요.", body["evidence"]["action"]
        )
        paid.assert_awaited_once()

    def test_ids_resolve_to_original_speech_not_model_copied_quote(self):
        record, quotes, warnings = checked_record(response(), TEXT, "")
        self.assertEqual(record["request"], "연금 신청 문의")
        self.assertEqual(record["visit_status"], "확인 필요")
        self.assertIn("자동이체로 해드릴 거예요.", quotes["action"][1])
        self.assertFalse(warnings)

    def test_retains_explicit_first_payment_and_separate_pension_notices(self):
        from record_policy import retain_explicit_details

        record = {"action": "노령연금 상담"}
        evidence = {"action": []}
        sources = source_rows(
            "화자 1: 2027년 1월 25일에 첫 지급 예정입니다.\n"
            "화자 1: 분할연금제도를 설명드리겠습니다.\n"
            "화자 1: 급여의 중복조정에 대해서도 안내드리겠습니다.\n"
            "화자 1: 소득이 일정 기준을 초과하면 연금액이 감액될 수 있습니다.\n"
            "화자 1: 매년 1월 물가변동률을 반영합니다.\n"
            "화자 1: 25일이 주말이나 공휴일인 경우 그 전 영업일에 지급됩니다.\n"
            "화자 1: 매달 25일에 연금이 지급됩니다."
        )
        retain_explicit_details(record, evidence, sources)
        self.assertIn("2027년 1월 25일 첫 지급 예정", record["action"])
        self.assertIn("분할연금 제도 안내", record["action"])
        self.assertIn("중복급여 조정 안내", record["action"])
        self.assertIn("소득 활동에 따른 노령연금액 감액제도 안내", record["action"])
        self.assertIn("매년 1월 물가변동 반영 안내", record["action"])
        self.assertIn("25일이 휴일이면 전 영업일 지급 안내", record["action"])
        self.assertEqual(evidence["action"], list(sources.values())[:-1])

    def test_whitespace_only_differences_preserve_supported_field(self):
        data = response()
        data["evidence"]["action"] = ["농어민으로해서도와드릴게요."]
        record, quotes, _ = checked_record(data, TEXT, "")
        self.assertNotEqual(record["action"], "확인 필요")
        self.assertEqual(quotes["action"], ["화자 B: 농어민으로 해서 도와드릴게요."])

    def test_invalid_reference_affects_only_its_field(self):
        data = response()
        data["evidence"]["request"] = ["S999"]
        record, quotes, _ = checked_record(data, TEXT, "")
        self.assertEqual(record["request"], "확인 필요")
        self.assertEqual(record["action"], "농어민 지원 및 자동이체 안내")
        self.assertEqual(quotes["request"], [])

    def test_changed_meaning_is_not_accepted_as_whitespace_difference(self):
        data = response()
        data["evidence"]["action"] = ["농어민 지원을 완료했습니다."]
        record, _, _ = checked_record(data, TEXT, "")
        self.assertEqual(record["action"], "확인 필요")

    def test_summary_schema_and_payload_use_source_ids_once(self):
        result = {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps(
                            {**response(), "classifications": []}, ensure_ascii=False
                        )
                    },
                }
            ]
        }
        with patch("app.api_call", new_callable=AsyncMock, return_value=result) as paid:
            r = TestClient(app).post(
                "/api/summary", json={"transcript": TEXT, "reviewed": True}
            )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertNotEqual(body["record"]["action"], "확인 필요")
        sent = paid.call_args.args[0]
        rows = json.loads(sent["messages"][1]["content"])
        self.assertEqual(
            rows[0], {"id": "S1", "text": "화자 A: 노령연금을 신청하려고요."}
        )
        schema = sent["response_format"]["json_schema"]["schema"]
        self.assertEqual(schema["$defs"]["source_ref"]["enum"], list(source_rows(TEXT)))
        for key in FIELDS:
            self.assertEqual(
                schema["properties"]["evidence"]["properties"][key]["items"],
                {"$ref": "#/$defs/source_ref"},
            )
        paid.assert_awaited_once()

    def test_asset_mismatch_blocks_paid_request(self):
        with (
            patch("app.assets_ready", return_value=False),
            patch("app.api_call", new_callable=AsyncMock) as paid,
        ):
            r = TestClient(app).post(
                "/api/summary", json={"transcript": TEXT, "reviewed": True}
            )
        self.assertEqual(r.status_code, 409)
        paid.assert_not_called()

    def test_old_browser_build_cannot_call_new_server(self):
        with patch("app.api_call", new_callable=AsyncMock) as paid:
            r = TestClient(app).post(
                "/api/summary",
                headers={"x-app-build": "old-build"},
                json={"transcript": TEXT, "reviewed": True},
            )
        self.assertEqual(r.status_code, 409)
        paid.assert_not_called()

    def test_health_reports_backend_and_asset_readiness(self):
        data = TestClient(app).get("/healthz").json()
        self.assertEqual(data["version"], "1.6.06")
        self.assertEqual(data["build"], "critical-claim-validation")
        self.assertTrue(data["assets_ready"])


class NumericReviewTests(unittest.TestCase):
    def test_numeric_review_formats_supported_values_and_marks_unsupported_values(self):
        from record_policy import review_record_numbers

        record = {
            "request": "추납 신청",
            "action": "월 보험료 9만 6230원, 91개월",
            "follow_up": "",
        }
        self.assertTrue(review_record_numbers(record, "월 보험료 96,230원, 119개월"))
        self.assertEqual(record["action"], "월 보험료 96,230원, [개월 수 확인 필요]")

    def test_approximate_manwon_remains_in_spoken_units(self):
        from record_policy import review_record_numbers

        record = {
            "request": "",
            "action": "약 1,145만 원 / 9만 6230원",
            "follow_up": "",
        }
        self.assertFalse(review_record_numbers(record, "약 1145만 원, 96,230원"))
        self.assertEqual(record["action"], "약 1,145만 원 / 96,230원")


class SummaryGroundingRegressionTests(unittest.TestCase):
    def test_accepted_offer_recovers_missing_amounts_and_months(self):
        from record_policy import retain_explicit_details, review_record_numbers

        transcript = (
            "고객: 추납 신청하러 왔어요.\n"
            "직원: 119개월, 월 96,230원 기준으로 일시납하면 총 약 1,145만 원이고 예상연금액은 52만 원에서 72만 원으로 올라갑니다.\n"
            "고객: 그 조건대로 일시납으로 접수해 주세요.\n"
            "직원: 접수했고 가상계좌는 문자로 보내드릴 예정입니다. 다음 달 말일까지 입금해 주세요."
        )
        sources = source_rows(transcript)
        record = {
            "request": "추납 신청",
            "action": "일시납으로 접수 완료",
            "follow_up": "",
        }
        evidence = {"action": []}
        retain_explicit_details(record, evidence, sources)
        self.assertFalse(review_record_numbers(record, transcript))
        for part in (
            "119개월 추납 신청 결정",
            "96,230원 기준",
            "약 1,145만 원",
            "520,000원에서 720,000원",
        ):
            self.assertIn(part, record["action"])
        self.assertIn(sources["S2"], evidence["action"])
        self.assertIn(sources["S3"], evidence["action"])

    def test_removes_invented_year_and_does_not_turn_account_policy_into_debit(self):
        from record_policy import review_record_grounding

        record = {
            "request": "자동이체 변경",
            "action": "변경 접수\n이번 회차는 기존 계좌로 출금됨.",
            "follow_up": "2024-02-12 재방문 예정",
            "uncertainties": "",
        }
        evidence = {
            "action": ["직원: 이번 회차는 기존 계좌입니다."],
            "follow_up": ["고객: 2월 12일에 다시 방문할게요."],
        }
        self.assertEqual(len(review_record_grounding(record, evidence)), 2)
        self.assertEqual(record["action"], "변경 접수\n이번 회차 기존 계좌 적용 안내")
        self.assertEqual(record["follow_up"], "2월 12일 재방문 예정")

    def test_atomic_facts_require_literal_support_and_matching_amount(self):
        from record_policy import append_grounded_facts

        record = {"request": "보험료 문의", "action": "납부 안내", "follow_up": ""}
        evidence = {"action": []}
        source = "직원: 월 보험료는 96,230원입니다."
        facts = [
            {
                "source_id": "S1",
                "quote": "월 보험료는 96,230원",
                "text": "월 보험료 96,230원",
            },
            {
                "source_id": "S1",
                "quote": "월 보험료는 96,230원",
                "text": "월 보험료 6,230원",
            },
            {"source_id": "S1", "quote": "출금 완료됐습니다.", "text": "출금 완료"},
        ]
        append_grounded_facts(record, evidence, facts, {"S1": source})
        self.assertEqual(record["action"], "납부 안내\n월 보험료 96,230원")
        self.assertEqual(evidence["action"], [source])


class OutcomeGuardTests(unittest.TestCase):
    @staticmethod
    def outcome_record(action, complaint=None):
        record = {"request": "", "action": action, "follow_up": "", "uncertainties": ""}
        if complaint is not None:
            record["complaint_reason"] = complaint
        return record, {key: [] for key in record}

    def test_comparison_amount_is_not_a_final_amount(self):
        from record_policy import fix_outcome_claims

        source = source_rows(
            "직원: 월 190,000원이면 예상연금이 80만 원인 비교 견적입니다. 현재 월 보험료는 95,000원입니다.\n"
            "고객: 두 배로 올리지 않을게요. 현재 보험료로 추납하고 싶어요."
        )
        record, evidence = self.outcome_record(
            "월 보험료 95,000원으로 신청\n추납 시 예상연금은 800,000원"
        )
        self.assertTrue(fix_outcome_claims(record, evidence, source))
        self.assertEqual(record["action"], "월 보험료 95,000원으로 신청")

    def test_payment_intent_cannot_turn_into_nonpayment_decision(self):
        from record_policy import fix_outcome_claims, recover_outcome_details

        source = source_rows(
            "직원: 미납 내역은 7개월분이고 그중 이번에 납부하실 건 2개월분입니다.\n"
            "고객: 나머지는 아직 납부하지 않겠습니다."
        )
        record, evidence = self.outcome_record(
            "2개월분 미납 처리로 결정\n미납 내역 7개월분"
        )
        self.assertTrue(fix_outcome_claims(record, evidence, source))
        recover_outcome_details(record, evidence, source)
        self.assertIn("이번에 2개월분 납부 예정", record["action"])
        self.assertIn("미납 내역 7개월분", record["action"])
        self.assertIn("나머지 미납분은 이번에 납부하지 않기로 함", record["action"])

    def test_complaint_keeps_claim_attributed_without_promising_correction(self):
        from record_policy import fix_outcome_claims, recover_outcome_details

        source = source_rows(
            "고객: 자동이체 불만을 접수해 주세요. 이미 변경했다고 들었는데 기존 계좌에서 출금 때문에 불편합니다.\n"
            "직원: 오늘 정정 처리는 아직 안 했고 다음 주까지 확인하겠습니다."
        )
        record, evidence = self.outcome_record(
            "정정 처리 예정일 안내됨\n기존 계좌에서 출금 중",
            "자동이체 변경이 완료되지 않았음",
        )
        self.assertTrue(fix_outcome_claims(record, evidence, source))
        recover_outcome_details(record, evidence, source)
        self.assertEqual(record["action"], "당일 정정 처리 없음")
        self.assertIn("민원인 진술", record["complaint_reason"])
        self.assertIn("변경했다고 들었는데", record["complaint_reason"])
        self.assertNotIn("완료되지 않았음", record["complaint_reason"])
