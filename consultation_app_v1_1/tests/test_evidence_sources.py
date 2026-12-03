import json
import unittest
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
from app import app, FIELDS, checked_record, source_rows

TEXT = "화자 A: 노령연금을 신청하려고요.\n화자 B: 일단 신분증 한 번 주시겠어요?\n화자 B: 농어민으로 해서 도와드릴게요.\n화자 B: 자동이체로 해드릴 거예요.\n화자 B: 금액과 연락 시각은 확인해 주세요."


def response():
    record = {k: "확인 필요" for k in FIELDS}
    record.update(
        request="연금 신청 문의",
        action="농어민 지원 및 자동이체 안내",
        category="연금·보험료 상담",
        uncertainties="금액과 연락 시각 확인",
    )
    evidence = {k: [] for k in FIELDS}
    evidence.update(
        request=["S1"], action=["S3", "S4"], category=["S1", "S3"], uncertainties=["S5"]
    )
    return {"record": record, "evidence": evidence}


class EvidenceSourceTests(unittest.TestCase):
    def test_ids_resolve_to_original_speech_not_model_copied_quote(self):
        record, quotes, warnings = checked_record(response(), TEXT, "")
        self.assertEqual(record["request"], "연금 신청 문의")
        self.assertEqual(record["visit_status"], "확인 필요")
        self.assertIn("자동이체로 해드릴 거예요.", quotes["action"][1])
        self.assertFalse(warnings)

    def test_whitespace_only_differences_preserve_supported_field(self):
        data = response()
        data["evidence"]["action"] = ["농어민으로해서도와드릴게요."]
        record, quotes, _ = checked_record(data, TEXT, "")
        self.assertNotEqual(record["action"], "확인 필요")
        self.assertEqual(quotes["action"], ["화자 B: 농어민으로 해서 도와드릴게요."])

    def test_invalid_reference_affects_only_its_field(self):
        data = response()
        data["evidence"]["request"] = ["S999"]
        record, quotes, _ = checked_record(data, TEXT, "")
        self.assertEqual(record["request"], "확인 필요")
        self.assertEqual(record["action"], "농어민 지원 및 자동이체 안내")
        self.assertEqual(quotes["request"], [])

    def test_changed_meaning_is_not_accepted_as_whitespace_difference(self):
        data = response()
        data["evidence"]["action"] = ["농어민 지원을 완료했습니다."]
        record, _, _ = checked_record(data, TEXT, "")
        self.assertEqual(record["action"], "확인 필요")

    def test_summary_schema_and_payload_use_source_ids_once(self):
        result = {
            "choices": [
                {
                    "finish_reason": "stop",
                    "message": {
                        "content": json.dumps(
                            {**response(), "classifications": []}, ensure_ascii=False
                        )
                    },
                }
            ]
        }
        with patch("app.api_call", new_callable=AsyncMock, return_value=result) as paid:
            r = TestClient(app).post(
                "/api/summary", json={"transcript": TEXT, "reviewed": True}
            )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertNotEqual(body["record"]["action"], "확인 필요")
        sent = paid.call_args.args[0]
        rows = json.loads(sent["messages"][1]["content"])
        self.assertEqual(
            rows[0], {"id": "S1", "text": "화자 A: 노령연금을 신청하려고요."}
        )
        schema = sent["response_format"]["json_schema"]["schema"]
        self.assertEqual(schema["$defs"]["source_ref"]["enum"], list(source_rows(TEXT)))
        for key in FIELDS:
            self.assertEqual(
                schema["properties"]["evidence"]["properties"][key]["items"],
                {"$ref": "#/$defs/source_ref"},
            )
        paid.assert_awaited_once()

    def test_asset_mismatch_blocks_paid_request(self):
        with (
            patch("app.assets_ready", return_value=False),
            patch("app.api_call", new_callable=AsyncMock) as paid,
        ):
            r = TestClient(app).post(
                "/api/summary", json={"transcript": TEXT, "reviewed": True}
            )
        self.assertEqual(r.status_code, 409)
        paid.assert_not_called()

    def test_old_browser_build_cannot_call_new_server(self):
        with patch("app.api_call", new_callable=AsyncMock) as paid:
            r = TestClient(app).post(
                "/api/summary",
                headers={"x-app-build": "old-build"},
                json={"transcript": TEXT, "reviewed": True},
            )
        self.assertEqual(r.status_code, 409)
        paid.assert_not_called()

    def test_health_reports_backend_and_asset_readiness(self):
        data = TestClient(app).get("/healthz").json()
        self.assertEqual(data["version"], "1.5")
        self.assertEqual(data["build"], "hashtags-security-2")
        self.assertTrue(data["assets_ready"])
