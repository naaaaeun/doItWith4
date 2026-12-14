import unittest

from fastapi.testclient import TestClient

from app import app
from test_critical_preflight import call


class ReviewEvidenceTests(unittest.TestCase):
    def test_new_evidence_uses_masked_transcript(self):
        personal = "010-2468-1357"
        speech = f"직원: 새 계좌 출금일은 아직 미정입니다. 연락처는 {personal}입니다."
        with TestClient(app) as client:
            response = call(client, speech, "4월 11일 새 계좌 출금일에 확인")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("새 계좌 출금일 확인 필요", data["line"])
        self.assertNotIn("4월 11일", data["line"])
        self.assertTrue(data["review_items"])
        self.assertIn("[전화번호]", data["review_items"][0]["evidence"][0])
        self.assertNotIn(personal, response.text)
