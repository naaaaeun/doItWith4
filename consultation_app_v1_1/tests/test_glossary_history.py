import json
import unittest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient
from glossary import catalog, all_terms, select_terms
from record_policy import history_line, visit_label
from refinement import omit_routine
from app import app, FIELDS


class GlossaryTests(unittest.TestCase):
    def test_catalog_has_eight_domains_and_203_unique_terms(self):
        self.assertEqual(len(catalog()["topics"]), 8)
        self.assertEqual(len(all_terms()), 203)
        for term in [
            "임의계속가입",
            "납부재개",
            "조기노령연금",
            "반납금",
            "추납보험료",
            "실업크레딧",
            "농업경영체",
            "국민연금 안심통장",
            "초진일",
            "소득인정액",
        ]:
            self.assertIn(term, all_terms())

    def test_farm_context_uses_domain_hints_instead_of_first_forty(self):
        terms = select_terms("농화민이고 경영차가 있어 농사를 짓고 경작합니다.")
        self.assertLessEqual(len(terms), 40)
        for term in ["농어민", "경영체", "농어업인 연금보험료 지원"]:
            self.assertIn(term, terms)

    def test_early_pension_context_gets_specific_terms(self):
        terms = select_terms("조기노령연금과 소득활동 감액 A값 연기 신청 상담")
        for term in ["조기노령연금", "A값", "연기연금"]:
            self.assertIn(term, terms)

    def test_basic_pension_not_replaced_by_national_pension(self):
        terms = select_terms("기초연금 소득인정액 선정기준액 상담")
        self.assertIn("기초연금", terms)
        self.assertIn("소득인정액", terms)

    def test_no_context_provides_bounded_cross_domain_set(self):
        self.assertEqual(len(select_terms()), 40)

    def test_no_rates_or_example_numbers_in_hints(self):
        import re

        self.assertFalse(any(re.search(r"\d", t) for t in all_terms()))


class HistoryTests(unittest.TestCase):
    @staticmethod
    def record():
        return {
            "visit_status": "본인내방",
            "request": "농어민 보험료 지원 상담",
            "action": "지원액 및 납부액 안내",
            "category": "국민연금 보험료 납부·지원",
            "follow_up": "12월 31일까지 납부 안내",
            "uncertainties": "추가 확인사항 언급 없음",
        }

    def test_no_field_labels_or_consultation_timestamp(self):
        record = self.record()
        record["consultation_at"] = "2030-03-01T10:20"
        line = history_line(record)
        self.assertTrue(line.startswith("본인내방 / "))
        for text in [
            "민원요지:",
            "민원 요지:",
            "상담일시",
            "2030-03-01",
            "본인 내방 여부:",
        ]:
            self.assertNotIn(text, line)
        for value in [
            "보험료 지원",
            "지원액 및 납부액",
            "국민연금 보험료",
            "12월 31일",
        ]:
            self.assertIn(value, line)

    def test_no_claim_of_identity_verified(self):
        value, quotes, basis = visit_label(
            "확인 필요", [], "화자 1: 보험료를 납부하려고요."
        )
        self.assertEqual((value, quotes, basis), ("본인내방", [], "default"))

    def test_explicit_proxy_overrides_default(self):
        self.assertEqual(
            visit_label("본인내방", [], "화자 1: 어머니 대신 왔어요.")[0], "대리내방"
        )

    def test_explicit_companion_overrides_default(self):
        self.assertEqual(
            visit_label("본인내방", [], "화자 1: 남편과 같이 왔어요.")[0], "동반내방"
        )

    def test_manual_status_is_applied(self):
        self.assertEqual(
            visit_label("확인 필요", [], "상담 내용", "proxy"),
            ("대리내방", [], "manual"),
        )

    def test_time_in_follow_up_is_preserved(self):
        record = self.record()
        record["follow_up"] = "내일 오후 4:30까지 서류 제출"
        self.assertIn("4:30", history_line(record))

    def test_identity_routine_removed_but_required_documents_kept(self):
        self.assertEqual(
            omit_routine("신분증 요청, 대기 요청, 가족관계증명서 제출 안내"),
            "가족관계증명서 제출 안내",
        )

    def test_generic_value_prefix_stripped(self):
        record = self.record()
        record["request"] = "민원요지: 보험료 지원 문의"
        line = history_line(record)
        self.assertIn("보험료 지원 문의", line)
        self.assertNotIn("민원요지:", line)

    def test_response_has_default_visit_but_no_datetime(self):
        record = self.record()
        record["visit_status"] = "확인 필요"
        evidence = {
            key: [] if key in {"visit_status", "uncertainties"} else ["S1"]
            for key in FIELDS
        }
        response = {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps(
                            {
                                "record": record,
                                "evidence": evidence,
                                "classifications": [],
                            }
                        )
                    },
                }
            ]
        }
        with patch("app.api_call", new_callable=AsyncMock, return_value=response):
            result = TestClient(app).post(
                "/api/summary",
                json={
                    "transcript": "화자 1: 보험료 지원 및 납부 안내",
                    "reviewed": True,
                },
            )
        self.assertEqual(result.status_code, 200)
        data = result.json()
        self.assertEqual(data["record"]["visit_status"], "본인내방")
        self.assertNotIn("consultation_at", data["record"])
        self.assertNotIn("2030-03-01", data["line"])
        self.assertEqual(data["visit_basis"], "default")

    def test_invalid_visit_override_rejected(self):
        self.assertEqual(
            TestClient(app)
            .post(
                "/api/summary",
                json={"transcript": "발언", "reviewed": True, "visit_mode": "fake"},
            )
            .status_code,
            422,
        )


class CompactHistoryTests(unittest.TestCase):
    def test_absence_markers_omitted_and_tags_added(self):
        line = history_line(
            {
                "visit_status": "본인내방",
                "request": "자동이체 신청",
                "action": "신청 안내",
                "category": "문의 유형 확인 필요",
                "follow_up": "추가 일정 언급 없음",
                "uncertainties": "확인 필요",
                "complaint_reason": "확인 필요",
            },
            True,
            ["#납부상담", "#지역임의납부"],
        )
        self.assertEqual(
            line, "본인내방 / 자동이체 신청 / 신청 안내\n\n#납부상담 #지역임의납부"
        )

    def test_actual_negative_and_specific_followup_kept(self):
        line = history_line(
            {
                "visit_status": "본인내방",
                "request": "소득 없음",
                "follow_up": "12월 말까지 납부",
                "uncertainties": "가입기간 추가 확인 필요",
            }
        )
        self.assertIn("소득 없음", line)
        self.assertIn("12월 말까지 납부", line)
        self.assertIn("가입기간 추가 확인 필요", line)
