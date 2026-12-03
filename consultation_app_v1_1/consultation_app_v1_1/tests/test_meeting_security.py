import json
import os
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
from fastapi import HTTPException
from fastapi.testclient import TestClient
from app import app, FIELDS
from access import login_code, read_cookie


from security import JsonBodyLimitMiddleware


class ComplaintTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)

    def summary(
        self,
        checked=True,
        reason="같은 서류를 여러 번 제출하게 되어 불만",
        evidence=None,
    ):
        record = {k: "확인 필요" for k in FIELDS}
        record["visit_status"] = "본인내방"
        quotes = {k: [] for k in FIELDS}
        if checked:
            record["complaint_reason"] = reason
            quotes["complaint_reason"] = ["S1"] if evidence is None else evidence
        result = {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps(
                            {
                                "record": record,
                                "evidence": quotes,
                                "classifications": [],
                            }
                        )
                    },
                }
            ]
        }
        with patch("app.api_call", new_callable=AsyncMock, return_value=result) as api:
            response = self.client.post(
                "/api/summary",
                json={
                    "transcript": "화자 1: 같은 서류를 여러 번 내라고 해서 불편해요.",
                    "reviewed": True,
                    "is_complaint": checked,
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json(), api.call_args.args[0]

    def test_complaint_is_opt_in_and_has_evidence(self):
        body, payload = self.summary()
        self.assertIn("불만 사유: 같은 서류", body["line"])
        self.assertIn("같은 서류", body["evidence"]["complaint_reason"][0])
        schema = payload["response_format"]["json_schema"]["schema"]
        self.assertIn("complaint_reason", schema["properties"]["record"]["required"])
        self.assertIn("complaint_reason", schema["properties"]["evidence"]["required"])

    def test_unchecked_complaint_never_inserts_reason(self):
        body, payload = self.summary(checked=False)
        self.assertNotIn("불만 사유:", body["line"])
        self.assertNotIn(
            "complaint_reason",
            payload["response_format"]["json_schema"]["schema"]["properties"]["record"][
                "properties"
            ],
        )

    def test_unfounded_complaint_reason_is_not_kept(self):
        body, _ = self.summary(reason="담당자가 부당하게 거부함", evidence=["S999"])
        self.assertNotIn("부당하게", body["line"])
        self.assertIn("불만 사유: 구체적인 불만 사유 확인 필요", body["line"])


class SecurityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(
            os.environ,
            {
                "PUBLIC_DEPLOYMENT": "1",
                "SESSION_SECRET": "s" * 40,
                "TEST_ACCESS_CODES": json.dumps({"test": "test-valid-code-1234"}),
                "DEVELOPER_ACCESS_CODES": "{}",
                "USAGE_DB_PATH": self.temp.name + "/counters.db",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app, base_url="https://testserver")

    def test_auth_before_json_parsing(self):
        response = self.client.post("/api/summary", content=b"{" * 600000)
        self.assertEqual(response.status_code, 401)

    def test_security_headers_even_on_rejected_requests(self):
        for response in [
            self.client.get("/"),
            self.client.post("/api/summary", json={}),
            self.client.post(
                "/api/login", json={}, headers={"Origin": "https://evil.invalid"}
            ),
        ]:
            self.assertEqual(response.headers["X-Frame-Options"], "DENY")
            self.assertIn(
                "frame-ancestors 'none'", response.headers["Content-Security-Policy"]
            )
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn("microphone=(self)", response.headers["Permissions-Policy"])

    def test_failed_guess_throttle_does_not_lock_valid_codes(self):
        for _ in range(20):
            with self.assertRaises(HTTPException) as caught:
                login_code("wrong", "client1")
            self.assertEqual(caught.exception.status_code, 401)
        with self.assertRaises(HTTPException) as caught:
            login_code("wrong", "client1")
        self.assertEqual(caught.exception.status_code, 429)
        self.assertTrue(login_code("test-valid-code-1234", "client1"))
        with self.assertRaises(HTTPException) as caught:
            login_code("wrong", "client2")
        self.assertEqual(caught.exception.status_code, 401)

    def test_json_body_limits_and_error_headers(self):
        response = self.client.post("/api/login", content=b"x" * 4097)
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.client.post("/api/login", json={"code": "test-valid-code-1234"})
        self.assertEqual(
            self.client.post(
                "/api/summary", content=b"x" * (512 * 1024 + 1)
            ).status_code,
            413,
        )

    def test_oversized_cookie_is_rejected(self):
        self.assertIsNone(read_cookie("a" * 10000))

    def test_chunked_body_limit_without_content_length(self):
        import asyncio

        async def run():
            called = []
            sent = []

            async def inner(scope, receive, send):
                called.append(True)

            events = iter(
                [
                    {"type": "http.request", "body": b"x" * 3000, "more_body": True},
                    {"type": "http.request", "body": b"x" * 3000, "more_body": False},
                ]
            )

            async def receive():
                return next(events)

            async def send(event):
                sent.append(event)

            await JsonBodyLimitMiddleware(inner)(
                {"type": "http", "method": "POST", "path": "/api/login", "headers": []},
                receive,
                send,
            )
            self.assertFalse(called)
            self.assertEqual(sent[0]["status"], 413)

        asyncio.run(run())

    def test_logged_out_token_cannot_be_reused(self):
        from access import COOKIE

        self.client.post("/api/login", json={"code": "test-valid-code-1234"})
        old = self.client.cookies.get(COOKIE)
        self.assertIsNotNone(read_cookie(old))
        self.client.post("/api/logout")
        self.assertIsNone(read_cookie(old))
        replay = TestClient(app, base_url="https://testserver")
        replay.cookies.set(COOKIE, old)
        self.assertEqual(
            replay.post(
                "/api/summary", json={"transcript": "발언", "reviewed": True}
            ).status_code,
            401,
        )

    def test_validation_errors_never_echo_codes_or_transcript(self):
        secret = "PRIVATE-CODE-DO-NOT-ECHO"
        response = self.client.post(
            "/api/login", json={"code": secret, "extra": secret}
        )
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(secret, response.text)
        self.client.post("/api/login", json={"code": "test-valid-code-1234"})
        response = self.client.post(
            "/api/summary", json={"transcript": secret, "reviewed": "not-a-boolean"}
        )
        self.assertEqual(response.status_code, 422)
        self.assertNotIn(secret, response.text)

    def test_protected_busy_request_rejected_before_processing(self):
        self.client.post("/api/login", json={"code": "test-valid-code-1234"})
        with (
            patch("app.admission") as gate,
            patch("app.api_call", new_callable=AsyncMock) as paid,
        ):
            gate.locked.return_value = True
            response = self.client.post(
                "/api/summary", json={"transcript": "발언", "reviewed": True}
            )
        self.assertEqual(response.status_code, 429)
        paid.assert_not_called()

    def test_private_files_and_openapi_are_not_served(self):
        for path in [
            "/.env",
            "/access.py",
            "/classification.json",
            "/openapi.json",
            "/.data/usage.sqlite3",
            "/static/../access.py",
        ]:
            self.assertEqual(self.client.get(path).status_code, 404)

    def test_contiguous_identity_numbers_are_masked(self):
        from app import mask_pii

        result = mask_pii("9001011234567 연락처 0212345678")
        self.assertNotIn("9001011234567", result)
        self.assertNotIn("0212345678", result)

    def test_daily_counter_uses_korean_calendar_day(self):
        from datetime import datetime, timezone
        import access
        from access import current_user, reserve_api_call, db

        class FakeDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 3, 16, 0, tzinfo=timezone.utc).astimezone(tz)

        token = current_user.set("unit-trial")
        try:
            with patch.object(access, "datetime", FakeDateTime):
                reserve_api_call()
        finally:
            current_user.reset(token)
        conn = db()
        try:
            self.assertIsNotNone(
                conn.execute(
                    "SELECT 1 FROM counters WHERE period='day:2026-12-04'"
                ).fetchone()
            )
        finally:
            conn.close()

    def test_relogin_after_logout_issues_a_distinct_valid_token(self):
        from access import COOKIE

        self.client.post("/api/login", json={"code": "test-valid-code-1234"})
        old = self.client.cookies.get(COOKIE)
        self.client.post("/api/logout")
        self.client.post("/api/login", json={"code": "test-valid-code-1234"})
        fresh = self.client.cookies.get(COOKIE)
        self.assertNotEqual(old, fresh)
        self.assertIsNotNone(read_cookie(fresh))
        self.assertIsNone(read_cookie(old))

    def test_forged_logout_cookie_does_not_fill_revocation_store(self):
        from access import db, revoke_cookie

        revoke_cookie("forged-session-token")
        conn = db()
        try:
            self.assertEqual(
                conn.execute("SELECT count(*) FROM revoked_sessions").fetchone()[0], 0
            )
        finally:
            conn.close()

    def test_json_upload_has_a_total_deadline(self):
        import asyncio

        async def run():
            calls = []
            sent = []

            async def inner(scope, receive, send):
                calls.append(True)

            async def receive():
                raise AssertionError("Expired upload must not be read")

            async def send(event):
                sent.append(event)

            with patch("security.monotonic", side_effect=[0, 31]):
                await JsonBodyLimitMiddleware(inner)(
                    {
                        "type": "http",
                        "method": "POST",
                        "path": "/api/login",
                        "headers": [],
                    },
                    receive,
                    send,
                )
            self.assertFalse(calls)
            self.assertEqual(sent[0]["status"], 408)

        asyncio.run(run())

    def test_production_startup_rejects_missing_access_configuration(self):
        with patch.dict(
            os.environ,
            {
                "TEST_ACCESS_CODES": "{}",
                "DEVELOPER_ACCESS_CODES": "{}",
                "SESSION_SECRET": "",
            },
        ):
            with self.assertRaises(RuntimeError), TestClient(app):
                pass

    def test_audio_decoder_cannot_follow_external_playlists(self):
        import av
        from app import normalize_audio
        from test_diarization import wav

        with patch("av.open", wraps=av.open) as decoder:
            self.assertTrue(normalize_audio(wav()).startswith(b"RIFF"))
        self.assertEqual(
            decoder.call_args.kwargs["options"]["protocol_whitelist"], "pipe"
        )
        self.assertNotIn("hls", decoder.call_args.kwargs["options"]["format_whitelist"])
        with self.assertRaises(HTTPException):
            normalize_audio(
                b"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nfile:///does-not-exist/example.ts\n#EXT-X-ENDLIST\n"
            )

    def test_decoder_allowlist_keeps_actual_browser_audio_containers(self):
        import av
        import io
        import wave
        import numpy as np
        from app import normalize_audio

        for format_name, codec in [
            ("webm", "libopus"),
            ("mp4", "aac"),
            ("ogg", "libopus"),
        ]:
            with self.subTest(container=format_name):
                output = io.BytesIO()
                with av.open(output, mode="w", format=format_name) as container:
                    stream = container.add_stream(codec, rate=48000)
                    stream.layout = "mono"
                    samples = (
                        0.1 * np.sin(2 * np.pi * 440 * np.arange(48000) / 48000)
                    ).astype(np.float32)[None, :]
                    frame = av.AudioFrame.from_ndarray(
                        samples, format="flt", layout="mono"
                    )
                    frame.sample_rate = 48000
                    for packet in stream.encode(frame):
                        container.mux(packet)
                    for packet in stream.encode(None):
                        container.mux(packet)
                decoded = normalize_audio(output.getvalue())
                with wave.open(io.BytesIO(decoded), "rb") as result:
                    self.assertEqual(result.getframerate(), 16000)
                    self.assertEqual(result.getnchannels(), 1)
                    self.assertTrue(14000 <= result.getnframes() <= 18000)
