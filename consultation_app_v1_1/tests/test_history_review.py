import unittest

from history_review import collect_holds, hold_unverified_values, relevant_quotes
from record_policy import history_line


class HistoryReviewTests(unittest.TestCase):
    def test_holds_values_and_rejected_status_across_fields(self):
        original = {
            "action": "환급 금액 700,000원",
            "category": "자동이체 변경 완료",
            "follow_up": "2월 19일까지 서류 제출",
            "uncertainties": "",
        }
        record = {**original, "category": "자동이체 변경 문의"}
        evidence = {key: [] for key in record}
        sources = {
            "S1": "직원: 서류는 2월 18일까지 제출해 주세요.",
            "S2": "직원: 환급 금액은 아직 확정하지 않았습니다.",
        }
        review = []
        hold_unverified_values(record, sources, review)
        collect_holds(original, record, evidence, evidence, review)
        line = history_line(record)
        self.assertNotIn("700,000원", line)
        self.assertNotIn("2월 19일", line)
        self.assertNotIn("자동이체 변경 완료", line)
        for label in ("금액 확인 필요", "날짜 확인 필요", "변경 상태 확인 필요"):
            self.assertIn(label, line)
        self.assertTrue(all(item["original"] and item["reason"] for item in review))

    def test_completion_dedup_keeps_other_facts(self):
        entries = []
        line = history_line(
            {
                "request": "추납 신청 접수",
                "action": "일시납 선택\n추납 신청 접수 완료\n노령연금 청구서 접수",
            },
            entries=entries,
        )
        self.assertNotIn("추납 신청 접수 /", line)
        self.assertIn("일시납 선택", line)
        self.assertIn("노령연금 청구서 접수", line)
        completed = next(i for i in entries if i["text"] == "추납 신청 접수 완료")
        self.assertEqual(set(completed["fields"]), {"request", "action"})

    def test_evidence_does_not_attach_an_unrelated_sentence(self):
        quotes = ["직원: 위임장 필요", "직원: 4월 15일 서류 제출"]
        self.assertEqual(relevant_quotes("위임장 필요", quotes)[0], quotes[:1])
        self.assertFalse(relevant_quotes("5월 15일 보험료 12만 원 납부", quotes)[0])
