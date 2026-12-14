import unittest

from fastapi.testclient import TestClient

from app import app
from test_critical_preflight import call


class ConsequentialFactsTests(unittest.TestCase):
    def test_amount_keeps_its_role_and_status(self):
        with TestClient(app) as client:
            for value in ("80,000원", "약 12만 원"):
                source = (
                    f"직원: 전체 월 보험료는 {value}, 지원 예상액은 약 3만 원입니다."
                )
                line = call(
                    client, source, f"가입자 납부 예정 보험료 {value}\n지원액 약 3만 원"
                ).json()["line"]
                self.assertIn(f"전체 월 보험료 {value}", line)
                self.assertIn("지원 예상액 약 3만 원", line)
                self.assertNotIn("가입자 납부 예정 보험료", line)

    def test_checking_prior_submission_does_not_require_resubmission(self):
        transcript = (
            "고객: 서류 재제출 건으로 불만을 접수해 주세요.\n"
            "직원: 2월 17일까지 자료 접수 여부를 확인한 후 전화 예정입니다."
        )
        with TestClient(app) as client:
            line = call(
                client,
                transcript,
                "서류 재제출 불만\n처리 상태 확인 및 재접수 안내\n"
                "2월 17일까지 자료 접수 여부 확인 후 전화 예정",
            ).json()["line"]
            self.assertIn("서류 재제출 불만", line)
            self.assertIn("2월 17일까지 자료 접수 여부 확인 후 전화 예정", line)
            self.assertNotIn("재접수 안내", line)
            genuine = call(
                client, "직원: 자료를 다시 접수해 달라고 안내했습니다.", "재접수 안내"
            ).json()["line"]
            self.assertIn("재접수 안내", genuine)
