import unittest
from unittest.mock import AsyncMock, patch
import os
from fastapi.testclient import TestClient
from app import app


class DeveloperUploadTests(unittest.TestCase):
    def test_disabled_upload_rejected(self):
        with (
            patch.dict(os.environ, {"DEV_AUDIO_UPLOAD": "0"}),
            patch("app.request_user", return_value="dev:fixture"),
            patch("app.transcribe", new_callable=AsyncMock) as analyze,
        ):
            response = TestClient(app).post("/api/dev/transcribe")
        self.assertEqual(response.status_code, 403)
        analyze.assert_not_called()

    def test_trial_has_no_upload_permission(self):
        with (
            patch.dict(os.environ, {"DEV_AUDIO_UPLOAD": "1"}),
            patch("app.request_user", return_value="trial-fixture"),
            patch("app.transcribe", new_callable=AsyncMock) as analyze,
        ):
            response = TestClient(app).post("/api/dev/transcribe")
        self.assertEqual(response.status_code, 403)
        analyze.assert_not_called()

    def test_developer_upload_reuses_analysis_pipeline(self):
        with (
            patch.dict(os.environ, {"DEV_AUDIO_UPLOAD": "1"}),
            patch("app.request_user", return_value="dev:fixture"),
            patch(
                "app.transcribe", new_callable=AsyncMock, return_value={"segments": []}
            ) as analyze,
        ):
            response = TestClient(app).post("/api/dev/transcribe")
        self.assertEqual(response.status_code, 200)
        analyze.assert_awaited_once()
