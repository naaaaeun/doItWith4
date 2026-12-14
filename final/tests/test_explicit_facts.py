"""High-impact corrections and evidence-backed fact recovery."""

import unittest

from app import source_rows
from explicit_facts import recover_explicit_facts
from outcome_validation import protect_critical_outcomes
from taxonomy import validate_classifications


class ExplicitFactTests(unittest.TestCase):
    def draft(self, transcript, action):
        sources = source_rows(transcript)
        record = {"action": action}
        evidence = {"action": []}
        warnings = protect_critical_outcomes(record, evidence, sources)
        recover_explicit_facts(record, evidence, sources)
        self.assertTrue(all(line in sources.values() for line in evidence["action"]))
        return record["action"], warnings

    def test_retirement_claim_does_not_inherit_catch_up_period(self):
        result, warnings = self.draft(
            "직원: 추후납부 가능한 기간은 18개월입니다. 추가로 내실 생각이 있으세요?\n"
            "고객: 아니요. 추납은 안 하고 지금 받을 수 있는 연금 그대로 신청하겠습니다.\n"
            "직원: 노령연금 청구만 접수했고 예상 월 지급액은 약 52만 원입니다.",
            "노령연금 청구 접수\n청구 기간은 18개월 가능\n추납 미희망",
        )
        self.assertNotIn("청구 기간", result)
        self.assertIn("추납 18개월 가능 안내", result)
        self.assertIn("추납 미희망", result)
        self.assertIn("예상 월 지급액 약 52만 원", result)
        self.assertTrue(warnings)

    def test_monthly_contribution_restart_does_not_create_a_new_enrollment(self):
        result, warnings = self.draft(
            "고객: 퇴사했고 3월분부터 다시 납부하려고요. 경영체 등록은 되어 있습니다.\n"
            "직원: 농어민 보험료 지원 상담입니다. 안내 기준 전체 월 보험료는 약 12만 원, 지원 예상액은 약 5만 원입니다.\n"
            "직원: 다음 조치는 검토 후 연락입니다.",
            "경영체 등록 되어 있음\n재가입 예정",
        )
        self.assertNotIn("재가입", result)
        self.assertIn("3월분부터 보험료 납부 재개 요청", result)
        self.assertIn("월 보험료 약 12만 원", result)
        self.assertIn("보험료 지원 예상액 약 5만 원", result)
        self.assertIn("검토 후 연락 예정", result)
        self.assertTrue(warnings)

    def test_pension_monthly_amount_and_first_date_are_preserved(self):
        for amount, date in (
            ("735,400 원", "2027년 2월 25일"),
            ("약 89만 원", "2027년 3월 25일"),
            ("1,013,700 원", "2027년 4월 25일"),
        ):
            with self.subTest(amount=amount, date=date):
                result, _ = self.draft(
                    f"직원: 오늘 청구서는 접수됐습니다. 예상 월 지급액은 {amount}이고, 첫 지급 예정일은 {date}입니다.\n"
                    "직원: 매월 25일 지급이며 휴일이면 앞 영업일에 지급한다고 안내드렸습니다.",
                    "청구서 접수 상태\n예상 월 지급액 안내\n첫 지급 예정일 안내",
                )
                self.assertIn(f"예상 월 지급액 {amount}", result)
                self.assertIn(f"{date} 첫 지급 예정", result)

    def test_family_relationship_and_amounts_are_independent(self):
        for person, amount, total in (
            ("배우자", "약 2만 5천 원", "약 125만 5천 원"),
            ("어머니", "약 1만 7천 원", "약 93만 7천 원"),
            ("자녀", "약 1만 7천 원", "약 65만 7천 원"),
        ):
            with self.subTest(person=person):
                result, _ = self.draft(
                    f"고객: {person}도 부양 대상인지 봐주세요.\n직원: 오늘 심사 결과 "
                    f"{person} 한 분의 부양가족연금액을 적용해 접수합니다. "
                    f"기존 예상액은 월 78만 원, 추가액은 {amount}, 합계는 월 {total}입니다.",
                    "부양가족연금액 적용 접수\n부양가족연금 추가액\n월 지급액 총합",
                )
                self.assertIn(f"{person} 1명 부양가족연금액 적용", result)
                self.assertIn(f"{amount} 추가", result)
                self.assertIn(f"월 합계 {total}", result)

    def test_rejected_amount_and_replaced_visit_date(self):
        result, warnings = self.draft(
            "직원: 아까 192,300원이라고 말했는데 잘못 읽었습니다.\n"
            "직원: 정확한 추납 기준 월 보험료는 96,230원입니다.\n"
            "직원: 12월 14일에 다시 방문 가능하세요?\n"
            "고객: 그날은 못 갑니다. 12월 16일에 방문해서 추납 서류 제출하겠습니다.\n"
            "직원: 정정해서 12월 16일 방문으로 안내하겠습니다.",
            "월 보험료 192,300원\n12월 14일 재방문 예정",
        )
        self.assertNotIn("192,300원", result)
        self.assertNotIn("12월 14일", result)
        self.assertIn("월 보험료 96,230원", result)
        self.assertIn("12월 16일 재방문 예정", result)
        self.assertTrue(warnings)

    def test_account_application_is_not_a_debit(self):
        result, warnings = self.draft(
            "직원: 3월분부터 새 계좌가 적용되고 이번 회차는 기존 계좌입니다.",
            "이번 회차는 기존 계좌에서 출금\n변경 접수",
        )
        self.assertNotIn("기존 계좌에서 출금", result)
        self.assertIn("이번 회차 기존 계좌 적용", result)
        self.assertIn("3월분부터 새 계좌 적용 예정", result)
        self.assertTrue(warnings)

    def test_complaint_retains_attribution_and_exact_staff_response(self):
        transcript = (
            "고객: 지난번에 안내받은 회신 기한을 넘겨 불편합니다.\n"
            "직원: 오늘 정정 처리는 아직 안 했고 1월 22일까지 담당 부서에 확인 후 문자드리겠습니다."
        )
        record = {
            "action": "회신 기한을 넘겨 고객이 불편을 겪고 있다\n당일 정정 처리 없음",
            "complaint_reason": "민원인 진술 — 안내받은 회신 기한을 넘김",
        }
        sources = source_rows(transcript)
        evidence = {field: [] for field in record}
        self.assertTrue(protect_critical_outcomes(record, evidence, sources))
        recover_explicit_facts(record, evidence, sources)
        self.assertNotIn("회신 기한을 넘겨", record["action"])
        self.assertIn("1월 22일까지 담당 부서에 확인 후 문자 예정", record["action"])
        self.assertIn("당일 정정 처리 없음", record["action"])
        self.assertIn("민원인 진술", record["complaint_reason"])

    def test_dependent_pension_is_not_survivor_pension_tag(self):
        result, tags, warnings = validate_classifications(
            [
                {"topic_id": "benefit-survivor", "source_ids": ["S1"]},
                {"topic_id": "benefit-old-age", "source_ids": ["S1"]},
            ],
            {
                "S1": "직원: 노령연금 청구를 접수하고 배우자 부양가족연금액을 적용했습니다."
            },
        )
        self.assertEqual([item["id"] for item in result], ["benefit-old-age"])
        self.assertEqual(tags, ["#급여상담", "#노령연금"])
        self.assertTrue(warnings)
