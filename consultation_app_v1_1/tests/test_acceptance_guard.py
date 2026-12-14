import unittest

from fastapi.testclient import TestClient

from acceptance_guard import acceptance_state, protect_acceptance
from app import app
from test_critical_preflight import call


class AcceptanceGuardTests(unittest.TestCase):
    def test_short_statuses_are_distinct(self):
        for text, state in (
            ("접수 안 됨", "not_done"),
            ("접수 불가", "not_done"),
            ("접수 예정", "open"),
            ("접수 여부 확인", "open"),
            ("접수 완료", "done"),
            ("추납 신청 접수", "done"),
            ("지난달 추납 신청 접수", None),
        ):
            with self.subTest(text=text):
                self.assertEqual(acceptance_state(text, candidate=True), state)

    def test_negative_status_does_not_leak_to_other_operations(self):
        source = {
            "S1": "직원: 노령연금 신청을 접수했습니다.",
            "S2": "직원: 추납은 서류 미비로 접수 안 됨.",
        }
        record = {
            "request": "추납 신청 접수",
            "action": "노령연금 신청 접수\n오늘 추납 미접수",
        }
        protect_acceptance(record, {k: [] for k in record}, source)
        self.assertEqual(record["request"], "추납 접수 가능 여부 문의")
        self.assertEqual(record["action"], "노령연금 신청 접수\n오늘 추납 미접수")
        record["request"] = "추납 신청 접수"
        combined = {
            "S1": "직원: 노령연금 신청을 접수했고 추납은 서류 미비로 접수 안 됨."
        }
        protect_acceptance(record, {k: [] for k in record}, combined)
        self.assertEqual(record["request"], "추납 접수 가능 여부 문의")
        self.assertIn("노령연금 신청 접수", record["action"])

    def test_latest_confirmed_status_preserves_real_acceptance(self):
        record = {"request": "추납 신청 접수"}
        sources = {
            "S1": "직원: 추납은 접수 안 됨.",
            "S2": "고객: 추가 서류 가져왔어요.",
            "S3": "직원: 서류 확인했고 추납을 접수했습니다.",
        }
        self.assertEqual(protect_acceptance(record, {"request": []}, sources), [])
        self.assertEqual(record["request"], "추납 신청 접수")

    def test_misleading_title_at_summary_boundary(self):
        with TestClient(app) as client:
            for topic, title, expected in (
                ("추납", "추납 신청 접수", "추납 접수 가능 여부 문의"),
                ("자동이체 변경", "자동이체 변경 관련 서류 접수", "자동이체 변경 문의"),
            ):
                with self.subTest(topic=topic):
                    speech = f"고객: {topic} 때문에 왔습니다.\n직원: 서류가 없어 오늘은 접수하지 않았습니다."
                    prior = call(client, speech, "서류 미비로 접수 안 됨").json()
                    prior["record"]["request"] = title
                    prior["evidence"]["request"] = [speech.splitlines()[0]]
                    checked = call(client, speech, "", previous=prior).json()
                    self.assertEqual(checked["record"]["request"], expected)
                    self.assertIn("접수 안 됨", checked["line"])
