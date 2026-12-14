import unittest

from final_review import review_final_claims


class FinalReviewTests(unittest.TestCase):
    def check(self, lines, text, visit="본인내방"):
        record = {"action": text, "visit_status": visit}
        evidence = {"action": []}
        review_final_claims(record, evidence, {i: line for i, line in enumerate(lines)})
        return record["action"]

    def test_planned_and_completed_sms(self):
        for wrong in (
            "가상계좌는 문자로 보내줌",
            "가상계좌 문자 발송 완료",
            "가상계좌는 문자로 보내드렸습니다",
        ):
            with self.subTest(wrong=wrong):
                self.assertEqual(
                    self.check(["직원: 가상계좌는 문자로 보내드릴 예정입니다."], wrong),
                    "가상계좌 문자 발송 예정",
                )
        sent = "가상계좌는 문자로 보내드렸습니다."
        self.assertEqual(self.check(["직원: " + sent], sent), sent)

    def test_check_date_and_actual_debit_date(self):
        for date in ("4월 11일", "이번 달 20일"):
            quote = [
                "고객: 새 계좌 출금일은요?",
                f"직원: {date}에 확인해 주세요.",
            ]
            self.assertEqual(
                self.check(quote, f"{date} 새 계좌 출금일에 확인하라는 안내"),
                f"{date} 새 계좌 출금일 확인 예정",
            )
            actual = f"{date}에 출금됩니다"
            self.assertEqual(self.check([f"직원: {actual}."], actual), actual)

    def test_proxy_does_not_lose_no_acceptance_or_missing_document(self):
        source = [
            "직원: 위임서류가 없어서 오늘은 접수하지 않고 준비 서류만 안내했습니다."
        ]
        self.assertEqual(
            self.check(source, "준비 서류 안내", "대리내방"),
            "준비 서류 안내\n위임서류 필요\n당일 미접수",
        )

    def test_correct_holiday_rule_remains(self):
        rule = "25일이 휴일이면 전 영업일 지급 안내"
        self.assertEqual(
            self.check(["직원: " + rule], "휴일 연장 지급 안내\n" + rule), rule
        )

    def test_proxy_false_negative_not_added_after_acceptance(self):
        lines = [
            "직원: 위임서류가 없어서 오늘은 접수하지 않았습니다.",
            "직원: 서류를 확인하여 변경을 접수했습니다.",
        ]
        done = "자동이체 변경 접수 완료"
        self.assertEqual(self.check(lines, done, "대리내방"), done)

    def test_ambiguous_claim_loses_the_unverified_date(self):
        from final_review import review_final_claims

        sources = {"S1": "직원: 새 계좌 출금일은 아직 미정입니다."}
        record = {"action": "4월 11일 새 계좌 출금일에 확인"}
        evidence = {"action": []}
        review = []
        review_final_claims(record, evidence, sources, review)
        self.assertEqual(record["action"], "새 계좌 출금일 확인 필요")
        self.assertEqual(review[0]["evidence"], [sources["S1"]])
        self.assertIn("4월 11일", review[0]["original"])
        self.assertTrue(review[0]["reason"])
