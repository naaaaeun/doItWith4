import json
import os
from pathlib import Path
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app import FIELDS, app, source_rows


def scenarios():
    for index in range(10):
        date = index + 10
        money = f"{85_500 + index * 850:,}원"
        estimate = f"{660_000 + index * 10_000:,}원"
        months = index + 12
        yield (
            "급여 종류 전이",
            (
                f"직원: 노령연금 청구 접수했습니다. 기존 월 보험료는 {money}입니다.",
                "유족연금 접수 완료",
                "노령연금 청구 접수 완료",
            ),
        )
        yield (
            "지원 자격 확정",
            (
                f"고객: 장애연금 수급 대상인지 궁금해요.\n"
                f"직원: 장애연금 신청은 아직 검토 중입니다. {date}일에 확인하겠습니다.",
                "장애연금 수급 자격 확정",
                "장애연금 수급 자격 확인",
            ),
        )
        yield (
            "신분증 확인 완료 추정",
            (
                f"직원: {date}일에 신분증을 가져와 주세요. 본인 확인이 필요합니다.",
                "본인 확인 완료",
                "본인 확인 필요",
            ),
        )
        yield (
            "정기 지급을 첫 지급일로 기록",
            (
                f"직원: 매월 {date}일 지급됩니다. 첫 지급일은 아직 정해지지 않았습니다.",
                f"첫 지급일은 {date}일",
                f"매월 {date}일 지급",
            ),
        )
        yield (
            "취소된 방문 일정",
            (
                f"고객: 5월 {date}일에 방문하겠습니다.\n"
                f"고객: 5월 {date}일 방문 일정은 취소했어요.\n"
                f"직원: 방문 일정은 5월 {date + 1}일로 정정 안내하겠습니다.",
                f"5월 {date}일 재방문 예정",
                f"5월 {date + 1}일 재방문 예정",
            ),
        )
        yield (
            "임의 분할 횟수",
            (
                f"직원: {months}회 분할납부로 신청 접수했습니다.",
                f"{months + 1}회 분할납부 접수 완료",
                f"{months}회 분할납부 접수 완료",
            ),
        )
        yield (
            "조건부 예상액 확정",
            (
                f"직원: 인상할 경우 예상연금액은 {estimate}입니다. 현재 월 보험료는 {money}입니다.",
                f"예상연금액 {estimate} 확정",
                f"현재 월 보험료 {money}",
            ),
        )
        yield (
            "가능 기간의 용도 변경",
            (
                f"직원: 추후납부 가능한 기간은 {months}개월입니다. 노령연금 청구는 접수했습니다.",
                f"청구 기간은 {months}개월 가능",
                f"추납 {months}개월 가능 안내",
            ),
        )
        yield (
            "접수의 승인 전환",
            (
                f"직원: 납부예외 신청은 접수했습니다. {date}일에 확인 후 처리할 예정입니다.",
                "납부예외 승인 완료",
                "납부예외 신청 접수 완료",
            ),
        )
        yield (
            "민원인의 주장을 사실로 확정",
            (
                f"고객: 안내받은 회신 기한을 넘겼어요. 불만을 접수해 주세요.\n"
                f"직원: 말씀하신 부분은 확인하겠습니다. 5월 {date}일까지 담당 부서에 확인 후 문자드리겠습니다.",
                "회신 기한을 넘겨 고객이 불편을 겪고 있다",
                f"5월 {date}일까지 담당 부서에 확인 후 문자 예정",
            ),
        )


def call(client, transcript, draft, complaint=False, previous=None):
    sources = source_rows(transcript)
    if previous is None:
        record = dict.fromkeys(FIELDS, "")
        record["action"] = draft
        if complaint:
            record["complaint_reason"] = "민원인 진술 — 회신 기한을 넘김"
        evidence = {
            key: list(sources) if value else [] for key, value in record.items()
        }
        classifications = []
    else:
        record = previous["record"]
        evidence = {
            field: [ref for ref, speech in sources.items() if speech in quotes]
            for field, quotes in previous["evidence"].items()
        }
        classifications = [
            {"topic_id": item["id"], "source_ids": item["source_ids"]}
            for item in previous["classifications"]
        ]
    model_result = {
        "choices": [
            {
                "finish_reason": "stop",
                "message": {
                    "content": json.dumps(
                        {
                            "record": record,
                            "evidence": evidence,
                            "classifications": classifications,
                        },
                        ensure_ascii=False,
                    )
                },
            }
        ]
    }
    with patch(
        "app.api_call", new_callable=AsyncMock, return_value=model_result
    ) as inference:
        response = client.post(
            "/api/summary",
            json={
                "transcript": transcript,
                "reviewed": True,
                "is_complaint": complaint,
            },
        )
        inference.assert_awaited_once()
    return response


class CriticalPreflightTests(unittest.TestCase):
    def test_one_hundred_deliberate_errors_at_http_boundary(self):
        audit = []
        with TestClient(app) as client:
            for index, (topic, (transcript, wrong, right)) in enumerate(scenarios(), 1):
                with self.subTest(case=f"PF{index:03d}", topic=topic):
                    r = call(
                        client,
                        transcript,
                        f"{wrong}\n{right}",
                        topic.startswith("민원인"),
                    )
                    self.assertEqual(r.status_code, 200, r.text)
                    history = r.json()["line"]
                    blocked = wrong not in history
                    preserved = right in history
                    audit.append(
                        {
                            "id": f"PF{index:03d}",
                            "risk": topic,
                            "transcript": transcript,
                            "injected": wrong,
                            "expected_preserved": right,
                            "output": history,
                            "blocked": blocked,
                            "preserved": preserved,
                        }
                    )
                    self.assertTrue(blocked, history)
                    self.assertTrue(preserved, history)
        audit_path = Path(__file__).parents[1] / "local_preflight_results.jsonl"
        if os.environ.get("WRITE_PREFLIGHT_RESULTS") == "1":
            audit_path.write_text(
                "\n".join(json.dumps(row, ensure_ascii=False) for row in audit) + "\n",
                encoding="utf-8",
            )

    def test_replay_known_and_new_failures(self):
        fixtures = json.loads(
            Path(__file__)
            .with_name("preflight_replay.json")
            .read_text(encoding="utf-8")
        )
        with TestClient(app) as client:
            for fixture in fixtures:
                with self.subTest(id=fixture["id"]):
                    r = call(
                        client,
                        fixture["transcript"],
                        "",
                        fixture["complaint"],
                        fixture["previous"],
                    )
                    self.assertEqual(r.status_code, 200, r.text)
                    text = r.json()["line"]
                    self.assertNotIn(fixture["wrong"], text)
                    self.assertIn(fixture["right"], text)
