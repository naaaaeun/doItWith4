import json
import os
import tempfile
import unittest
from unittest.mock import patch, AsyncMock
from fastapi import HTTPException
from fastapi.testclient import TestClient
from access import (
    validate_config,
    make_cookie,
    read_cookie,
    identity,
    current_user,
    reserve_api_call,
)
from app import app


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(
            os.environ,
            {
                "PUBLIC_DEPLOYMENT": "1",
                "SESSION_SECRET": "s" * 40,
                "TEST_ACCESS_CODES": json.dumps(
                    {"person1": "a-valid-code-12345", "person2": "other-valid-12345"}
                ),
                "USAGE_DB_PATH": self.tmp.name + "/usage.db",
                "DAILY_API_LIMIT": "3",
                "USER_DAILY_API_LIMIT": "2",
                "USER_MINUTE_API_LIMIT": "5",
            },
        )
        self.env.start()
        self.client = TestClient(app, base_url="https://testserver")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_auth_required_before_paid_api(self):
        with patch("app.api_call", new_callable=AsyncMock) as api:
            r = self.client.post(
                "/api/summary", json={"transcript": "화자 A: 문의", "reviewed": True}
            )
            self.assertEqual(r.status_code, 401)
            api.assert_not_called()

    def test_login_cookie_secure_and_logout(self):
        r = self.client.post("/api/login", json={"code": "a-valid-code-12345"})
        self.assertEqual(r.status_code, 200)
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        self.assertIn("Secure", r.headers["set-cookie"])
        self.assertTrue(self.client.get("/api/status").json()["authenticated"])
        self.client.post("/api/logout")
        self.assertFalse(self.client.get("/api/status").json()["authenticated"])

    def test_invalid_login_and_forged_cookie(self):
        self.assertEqual(
            self.client.post("/api/login", json={"code": "wrong"}).status_code, 401
        )
        self.assertIsNone(read_cookie(make_cookie(identity("person1")) + "bad"))

    def test_public_config_fails_closed(self):
        with patch.dict(os.environ, {"TEST_ACCESS_CODES": "{}"}):
            with self.assertRaises(RuntimeError):
                validate_config()

    def test_invite_limit_not_reset_by_relogin(self):
        token = current_user.set(identity("person1"))
        try:
            reserve_api_call()
            reserve_api_call()
            with self.assertRaises(HTTPException) as e:
                reserve_api_call()
            self.assertEqual(e.exception.status_code, 429)
            # Signing a new session doesn't alter the stable code identity or SQLite counter.
            self.assertEqual(
                read_cookie(make_cookie(identity("person1"))), identity("person1")
            )
        finally:
            current_user.reset(token)

    def test_site_limit_shared_between_codes(self):
        token = current_user.set(identity("person1"))
        try:
            reserve_api_call()
            reserve_api_call()
        finally:
            current_user.reset(token)
        token = current_user.set(identity("person2"))
        try:
            reserve_api_call()
            with self.assertRaises(HTTPException):
                reserve_api_call()
        finally:
            current_user.reset(token)

    def test_paid_endpoint_quota_blocks_network(self):
        import httpx
        from app import FIELDS

        response = httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {
                            "content": json.dumps(
                                {
                                    "record": {k: "확인 필요" for k in FIELDS},
                                    "evidence": {k: [] for k in FIELDS},
                                    "classifications": [],
                                }
                            )
                        },
                    }
                ]
            },
        )
        network = AsyncMock()
        network.post.return_value = response
        cm = AsyncMock()
        cm.__aenter__.return_value = network
        self.client.post("/api/login", json={"code": "a-valid-code-12345"})
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "unit-test-placeholder"}),
            patch("app.httpx.AsyncClient", return_value=cm),
        ):
            body = {"transcript": "화자 A: 문의합니다.", "reviewed": True}
            self.assertEqual(
                self.client.post("/api/summary", json=body).status_code, 200
            )
            self.assertEqual(
                self.client.post("/api/summary", json=body).status_code, 200
            )
            self.assertEqual(
                self.client.post("/api/summary", json=body).status_code, 429
            )
            self.assertEqual(network.post.await_count, 2)

    def test_developer_bypasses_limits_without_using_trial_allowance(self):
        with patch.dict(
            os.environ,
            {"DEVELOPER_ACCESS_CODES": json.dumps({"dev1": "private-dev-code-12345"})},
        ):
            token = current_user.set("dev:" + identity("dev1"))
            try:
                for _ in range(100):
                    reserve_api_call()
            finally:
                current_user.reset(token)
            # Trial pool is still available after unlimited developer calls.
            token = current_user.set(identity("person1"))
            try:
                reserve_api_call()
                reserve_api_call()
            finally:
                current_user.reset(token)

    def test_code_rotation_revokes_existing_session(self):
        token = make_cookie(identity("person1"))
        self.assertIsNotNone(read_cookie(token))
        with patch.dict(
            os.environ,
            {"TEST_ACCESS_CODES": json.dumps({"person1": "new-private-code-12345"})},
        ):
            self.assertIsNone(read_cookie(token))

    def test_developer_login_role_and_removal(self):
        with patch.dict(
            os.environ,
            {"DEVELOPER_ACCESS_CODES": json.dumps({"dev1": "private-dev-code-12345"})},
        ):
            self.assertEqual(
                self.client.post(
                    "/api/login", json={"code": "private-dev-code-12345"}
                ).status_code,
                200,
            )
            self.assertEqual(
                self.client.get("/api/status").json()["access_role"], "developer"
            )
        self.assertFalse(self.client.get("/api/status").json()["authenticated"])

    def test_duplicate_trial_and_developer_code_rejected(self):
        with patch.dict(
            os.environ,
            {"DEVELOPER_ACCESS_CODES": json.dumps({"dev1": "a-valid-code-12345"})},
        ):
            with self.assertRaises(RuntimeError):
                validate_config()

    def test_removed_demo_does_not_bypass_access(self):
        with patch("app.api_call", new_callable=AsyncMock) as api:
            self.assertEqual(
                self.client.post(
                    "/api/transcribe", headers={"x-demo": "true"}
                ).status_code,
                401,
            )
            api.assert_not_called()

    def test_malformed_token_does_not_crash(self):
        for value in ["x", "x.y", "!.a", "null.abc"]:
            self.assertIsNone(read_cookie(value))


class RemovedDemoSecurityTest(unittest.TestCase):
    def test_summary_demo_flag_does_not_bypass_login(self):
        with patch.dict(
            os.environ,
            {
                "PUBLIC_DEPLOYMENT": "1",
                "SESSION_SECRET": "s" * 40,
                "TEST_ACCESS_CODES": json.dumps({"test": "a-valid-code-12345"}),
            },
        ):
            response = TestClient(app).post(
                "/api/summary",
                json={"transcript": "가상대화", "demo": True, "reviewed": True},
            )
            self.assertEqual(response.status_code, 401)
