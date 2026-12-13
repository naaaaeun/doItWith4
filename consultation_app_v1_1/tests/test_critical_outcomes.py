"""Regression cases for distinct facts that use overlapping words and values."""

import json
from pathlib import Path
import unittest

from app import source_rows
from outcome_validation import protect_critical_outcomes


class CriticalOutcomeTests(unittest.TestCase):
    def test_replay_original_failed_drafts(self):
        cases = json.loads(
            Path(__file__).with_name("critical_replay.json").read_text(encoding="utf-8")
        )
        for case in cases:
            with self.subTest(id=case["id"], version=case["version"]):
                warnings = protect_critical_outcomes(
                    case["record"], case["evidence"], source_rows(case["transcript"])
                )
                actual = "\n".join(case["record"].values())
                self.assertTrue(warnings)
                for phrase in case["remove"]:
                    self.assertNotIn(phrase, actual)
                for phrase in case["preserve"]:
                    self.assertIn(phrase, actual)

    def filter(self, transcript, draft, field="action"):
        record = {field: draft}
        evidence = {field: transcript.splitlines()}
        warnings = protect_critical_outcomes(record, evidence, source_rows(transcript))
        return record[field], warnings

    def test_conditional_quote_is_not_final_in_any_summary_field(self):
        for amount, quote in (
            ("680,000원", "68만 원"),
            ("790,000원", "79만 원"),
            ("1,055,000원", "105만 5000원"),
        ):
            source = (
                f"직원: 보험료를 두 배로 올리면 예상연금 {quote}인 비교 견적입니다. "
                "현재 월 보험료는 85,500원입니다.\n"
                "직원: 월 85,500원 기준으로 60개월 신청 접수했습니다."
            )
            for name in (
                "연금 예상액은",
                "이번 신청의 월 지급액은",
                "최종 지급 예상 금액",
                "월",
            ):
                for field in (
                    "request",
                    "action",
                    "follow_up",
                    "uncertainties",
                    "complaint_reason",
                ):
                    with self.subTest(field=field, name=name, amount=amount):
                        actual, warnings = self.filter(
                            source, f"{name} {amount}", field
                        )
                        self.assertEqual(actual, "")
                        self.assertTrue(warnings)

    def test_confirmed_and_comparison_amounts_remain_distinct(self):
        source = (
            "직원: 보험료를 두 배로 올리면 예상연금액 68만 원입니다. "
            "현재 월 보험료는 85,500원입니다.\n"
            "직원: 60개월 신청 접수했습니다."
        )
        draft = "월 보험료 85,500원\n두 배 납부 시 예상연금액 680,000원 안내"
        self.assertEqual(self.filter(source, draft), (draft, []))
        for wrong in (
            "노령연금인 경우 예상연금액 680,000원",
            "보험료를 세 배로 인상할 경우 예상연금액 680,000원",
        ):
            with self.subTest(wrong=wrong):
                self.assertEqual(self.filter(source, wrong)[0], "")

    def test_accepted_offer_survives(self):
        source = (
            "직원: 24개월, 월 91,200원 기준으로 일시납하면 총 약 219만 원이고 "
            "예상연금액은 61만 원에서 65만 원으로 올라갑니다.\n"
            "고객: 그 조건대로 일시납으로 접수해 주세요.\n"
            "직원: 접수했고 가상계좌는 문자로 보내드릴 예정입니다."
        )
        for phrase in (
            "월 보험료 91,200원 기준",
            "일시납 총액 약 219만 원 안내",
            "예상연금액 610,000원에서 650,000원으로 증가 안내",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.filter(source, phrase), (phrase, []))

    def test_money_role_certainty_and_order(self):
        examples = (
            ("직원: 월 보험료 85,500원입니다.", "예상연금액은 월 85,500원"),
            (
                "직원: 총액은 아직 확정 전이고 예상으로 약 91만 원입니다.",
                "총 납부액 910,000원으로 확정",
            ),
            (
                "직원: 예상연금액은 52만 원에서 72만 원으로 증가합니다.",
                "예상연금액 720,000원에서 520,000원으로 변경",
            ),
            ("직원: 기준 보험료는 월 85,500원입니다.", "월 보험료 85,000원"),
        )
        for source, draft in examples:
            with self.subTest(draft=draft):
                self.assertEqual(self.filter(source, draft)[0], "")

    def test_complaint_cannot_become_a_confirmed_transaction(self):
        source = (
            "고객: 이미 변경했다고 들었는데 기존 계좌에서 출금됐습니다.\n"
            "직원: 오늘 정정 처리는 아직 안 했고 12월 18일까지 출금 내역 조회 후 전화드리겠습니다."
        )
        for field in ("action", "request", "follow_up", "complaint_reason"):
            for draft in (
                "변경 처리가 아직 이루어지지 않음",
                "자동이체 변경이 완료되지 않았음",
                "기존 계좌에서 출금 중",
                "기존 계좌에서 출금 완료",
                "정정 처리 예정일은 12월 18일",
                "정정 처리가 완료됨",
            ):
                with self.subTest(field=field, draft=draft):
                    self.assertEqual(self.filter(source, draft, field)[0], "")
        for phrase in (
            "당일 정정 처리 없음",
            "12월 18일까지 출금 내역 조회 후 전화 예정",
            "민원인 진술 — 기존 계좌에서 출금됐음",
        ):
            with self.subTest(phrase=phrase):
                self.assertEqual(self.filter(source, phrase), (phrase, []))

    def test_transaction_statuses_and_speakers(self):
        for event, pending in (
            ("납부", "납부할 예정입니다"),
            ("출금", "출금할 예정입니다"),
            ("발송", "발송할 예정입니다"),
            ("접수", "접수할 예정입니다"),
            ("정정", "정정할 예정입니다"),
            ("변경", "변경할 예정입니다"),
            ("지급", "지급할 예정입니다"),
            ("승인", "승인할 예정입니다"),
        ):
            with self.subTest(event=event):
                for source in (
                    f"직원: {pending}.",
                    f"직원: 아직 {event} 처리가 되지 않았습니다.",
                    f"고객: {event}가 완료됐다고 들었습니다.",
                    f"고객: {event}가 완료됐나요?",
                ):
                    self.assertEqual(self.filter(source, f"{event} 완료")[0], "")
                confirmed = f"{event} 완료"
                self.assertEqual(
                    self.filter(f"직원: {event} 완료했습니다.", confirmed),
                    (confirmed, []),
                )

    def test_acceptance_does_not_mean_approval_or_application(self):
        source = "직원: 지점 확인 후 변경 접수했습니다. 3월분부터 새 계좌가 적용됩니다."
        for fact in ("변경 완료", "승인 완료", "새 계좌에서 출금 완료"):
            with self.subTest(fact=fact):
                self.assertEqual(self.filter(source, fact)[0], "")
        self.assertEqual(self.filter(source, "변경 접수 완료")[0], "변경 접수 완료")

    def test_current_account_and_status_temporal_scope(self):
        cases = (
            ("직원: 이번 회차는 기존 계좌로 출금됐습니다.", "새 계좌에서 출금 완료"),
            (
                "직원: 지난달에 출금 완료했습니다. 이번 달 출금 처리는 아직 안 했습니다.",
                "출금 완료",
            ),
            ("직원: 접수했습니다. 이후 접수가 취소됐습니다.", "접수 완료"),
            ("직원: 신청서를 접수했고 담당 부서에서 반려했습니다.", "승인 완료"),
        )
        for source, draft in cases:
            with self.subTest(draft=draft):
                self.assertEqual(self.filter(source, draft)[0], "")
        self.assertEqual(
            self.filter(
                "직원: 아까는 접수하지 않았습니다. 지금 접수 완료했습니다.", "접수 완료"
            )[0],
            "접수 완료",
        )

    def test_misbound_or_invented_calendar_dates(self):
        tests = (
            ("직원: 이번 달 25일까지 입금해 주세요.", "2023-10-25"),
            ("직원: 2월 12일에 다시 방문해 주세요.", "2024-02-12 재방문"),
            ("직원: 12월 18일까지 전화드릴 예정입니다.", "12월 18일까지 납부"),
            ("직원: 12월 18일까지 전화드릴 예정입니다.", "12월 18일 정정 예정"),
            (
                "직원: 12월 18일까지 직원이 전화하기로 했습니다.",
                "12월 18일까지 고객이 전화하기로 함",
            ),
        )
        for source, wrong in tests:
            with self.subTest(wrong=wrong):
                self.assertEqual(self.filter(source, wrong)[0], "")
        correct = "12월 18일까지 전화 예정"
        self.assertEqual(
            self.filter("직원: 12월 18일까지 전화드릴 예정입니다.", correct)[0], correct
        )

    def test_eligible_months_and_current_payment_intent(self):
        self.assertEqual(
            self.filter(
                "직원: 최대 119개월까지 가능합니다. 60개월 신청 접수했습니다.",
                "119개월 신청 접수 완료",
            )[0],
            "",
        )
        self.assertEqual(
            self.filter(
                "직원: 미납은 6개월분이고 이번에 납부하실 건 1개월분입니다.\n"
                "고객: 나머지는 아직 납부하지 않겠습니다.",
                "1개월분 미납 처리로 결정",
            )[0],
            "이번에 1개월분 납부 예정",
        )
