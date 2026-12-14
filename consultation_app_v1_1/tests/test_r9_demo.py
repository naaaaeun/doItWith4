"""Regression checks for v1.6.08-r9: two-voice roles, date binding, concise items."""

import unittest

import final_gate
from role_fallback import two_party_roles

TRANSCRIPT = [
    ("화자 1", "안녕하세요."),
    ("화자 2", "무슨 일로 오셨어요?"),
    ("화자 1", "저 추납하러 왔는데요."),
    ("화자 2", "네 본인 신분증 주세요."),
    ("화자 2", "추납 최대 119개월까지 가능하시고요."),
    ("화자 2", "납부 금액 책정될 예정인데 오늘 바로 신청하실 건가요?"),
    ("화자 2", "네 신청할게요."),
    ("화자 2", "현재 월 보험료가 9만 6230원이시기 때문에 한 대략 1145만 원 돈 납부 금액 나오시고 예상연금액은 52만 원에서"),
    ("화자 2", "72만 원으로 오르시는데 지금 바로 접수해 드릴까요?"),
    ("화자 1", "보험료를 2배 올리게 되면 어떻게 될까요?"),
    ("화자 2", "그럼 대략 추납 2200만 원 돈 정도 냈을 때로 봐드릴게요."),
    ("화자 1", "그럼 그냥 일시납으로 해주세요."),
    ("화자 2", "네 그럼 해당 신청서 작성해 주시고 문자로 가상계좌 보내드릴 테니까 다음 달 말일 내로만 이체 처리해 주시면 되세요."),
    ("화자 1", "네 감사합니다."),
]


def labelled():
    rows = [{"speaker": s, "text": t} for s, t in TRANSCRIPT]
    return two_party_roles(rows)


class TwoPartyRoles(unittest.TestCase):
    def test_roles_and_default_selection(self):
        rows = labelled()
        self.assertTrue(all(r["primary_selected"] for r in rows))
        self.assertEqual(rows[1]["speaker"], "직원")
        self.assertEqual(rows[2]["speaker"], "민원인")
        # A short answer attached to the staff voice after its own question.
        self.assertEqual(rows[6]["speaker"], "민원인")

    def test_third_main_voice_left_to_model(self):
        rows = [{"speaker": s, "text": t} for s, t in TRANSCRIPT]
        rows += [{"speaker": "화자 3", "text": t} for s, t in TRANSCRIPT if s == "화자 2"]
        self.assertIsNone(two_party_roles(rows))

    def test_brief_background_voice_not_selected(self):
        rows = [{"speaker": s, "text": t} for s, t in TRANSCRIPT]
        rows.append({"speaker": "화자 3", "text": "다음 분 오세요."})
        result = two_party_roles(rows)
        self.assertFalse(result[-1]["primary_selected"])
        self.assertTrue(result[-1]["background_candidate"])


class DemoGate(unittest.TestCase):
    def run_gate(self, items):
        sources = {f"S{i + 1}": f"{r['speaker']}: {r['text']}" for i, r in enumerate(labelled())}
        entries = [{"text": "본인내방", "fields": ["visit_status"]}, {"text": "추납 신청", "fields": ["request"]}]
        entries += [{"text": t, "fields": ["action"]} for t in items]
        result, _ = final_gate.gate_entries(entries, sources, {})
        return [e["text"] for e in result]

    def test_deadline_stays_with_transfer(self):
        texts = self.run_gate(["가상계좌 발송 기한은 다음 달 말일로 안내됨", "일시납 선택"])
        joined = " / ".join(texts)
        self.assertNotIn("발송 기한", joined)
        self.assertIn("다음 달 말일 내로만 이체 처리 요청", texts)

    def test_comparison_not_restored(self):
        joined = " / ".join(self.run_gate(["일시납 선택"]))
        self.assertNotIn("2200만", joined)
        self.assertIn("52만 원에서 72만 원", joined)

    def test_request_topic_kept(self):
        texts = self.run_gate(["96,230원 기준 추납 신청 요청"])
        self.assertIn("추납 신청", texts)


if __name__ == "__main__":
    unittest.main()
