import unittest
from fastapi.testclient import TestClient
from test_critical_preflight import call
from app import app, summary_request
from fact_pipeline import grounded_claims


class FactTests(unittest.TestCase):
    def test_constraints(self):
        for speech, kind, text, valid in [
            ("직원: 변경 접수했습니다.", "완료", "변경 접수 완료", True),
            ("고객: 변경 접수했습니다.", "완료", "변경 접수 완료", False),
            ("직원: 아직 변경하지 않았습니다.", "완료", "변경 완료", False),
            ("직원: 3월 12일에 회신하겠습니다.", "예정", "3월 13일 회신 예정", False),
            (
                "직원: 본인 연금 지급 예정입니다.",
                "예정",
                "배우자 연금 지급 예정",
                False,
            ),
            ("고객: 이번엔 신청하지 않을게요.", "거절", "신청 미희망", True),
        ]:
            fact = dict(
                kind=kind, text=text, quote=speech.split(": ")[1], source_id="S1"
            )
            with self.subTest(speech=speech):
                self.assertEqual(
                    bool(list(grounded_claims([fact], {"S1": speech}))), valid
                )

    def test_fact_response(self):
        speech = "직원: 가입내역 확인서를 우편으로 발송할 예정입니다."
        _, payload = summary_request({"S1": speech}, False)
        schema = payload["response_format"]["json_schema"]["schema"]
        self.assertIn("kind", schema["properties"]["facts"]["items"]["required"])
        fact = dict(
            kind="예정",
            text="가입내역 확인서 우편 발송 예정",
            quote=speech[4:],
            source_id="S1",
        )
        with TestClient(app) as client:
            result = call(
                client,
                speech,
                "",
                facts=[fact, {**fact, "kind": "완료", "text": "발송 완료"}],
            ).json()
            self.assertIn(fact["text"], result["line"])
            self.assertNotIn("발송 완료", result["line"])

    def test_distinct_meanings(self):
        with TestClient(app) as client:
            for source, wrong, right in [
                (
                    "직원: 고지 기한은 3월 24일입니다. 입금 후 확인 가능합니다.",
                    "3월 24일까지 입금 여부 확인 예정",
                    "납부 기한 3월 24일",
                ),
                (
                    "고객: 회신 기한을 넘겨 불편합니다.",
                    "답변 예정일이 이미 지남",
                    "불만 접수 요청",
                ),
                (
                    "고객: 이전 안내와 오늘 안내 금액이 달라요.",
                    "기존 안내액과 금일 고지액 불일치",
                    "불만 접수 요청",
                ),
            ]:
                with self.subTest(wrong=wrong):
                    result = call(
                        client, source, wrong + "\n" + right, source.startswith("고객")
                    ).json()
                    self.assertNotIn(wrong, result["line"])
                    self.assertIn(right, result["line"])

    def test_choice_reversal(self):
        with TestClient(app) as client:
            for first, second in [("일시납", "분할납부"), ("분할납부", "일시납")]:
                for join in [
                    "은 안 하고",
                    " 말고",
                    " 대신",
                    "이 아니라",
                    "은 하지 않고",
                ]:
                    for label in ["민원인", "고객", "신청인"]:
                        speech = f"{label}: {first}{join} {second}로 신청할게요."
                        for status in ["신청", "선택", "결정", "요청"]:
                            with self.subTest(speech=speech, status=status):
                                wrong = f"{first} {status}"
                                right = f"{second} {status}"
                                line = call(
                                    client, speech, wrong + "\n" + right
                                ).json()["line"]
                                self.assertNotIn(wrong, line)
                                self.assertIn(right, line)

    def test_declined_and_restored(self):
        with TestClient(app) as client:
            for q, k, t, ok in [
                (
                    "민원인: 보험료 납부는 하지 않겠습니다.",
                    "예정",
                    "보험료 납부 예정",
                    False,
                ),
                ("민원인: 이번에는 신청하지 않겠습니다.", "요청", "신청 요청", False),
                ("직원: 신청이 완료되었습니다.", "완료", "신청 완료", True),
                ("직원: 문자로 보내드릴게요.", "예정", "문자 발송 예정", True),
            ]:
                with self.subTest(q=q):
                    line = call(
                        client,
                        q,
                        "",
                        facts=[
                            dict(kind=k, text=t, quote=q.split(": ")[1], source_id="S1")
                        ],
                    ).json()["line"]
                    self.assertEqual(t in line, ok)
            line = call(
                client,
                "고객: 일시납은 안 할게요.\n고객: 다시 생각하니 일시납으로 할게요.",
                "일시납 선택",
            ).json()["line"]
            self.assertIn("일시납 선택", line)

    def test_refusal_across_speakers(self):
        with TestClient(app) as client:
            for role in ["민원인", "화자 2", "참석자 A"]:
                for phrase in [
                    "안 할게요",
                    "빼 주세요",
                    "제외해 주세요",
                    "하지 않겠습니다",
                ]:
                    for wrong in [
                        "일시납 선택",
                        "일시납 선택 안내",
                        "일시납 신청 결정",
                    ]:
                        with self.subTest(role=role, phrase=phrase, wrong=wrong):
                            source = f"직원: 일시납 신청 방법을 안내드립니다.\n{role}: 일시납은 {phrase}.\n{role}: 분납으로 할게요."
                            line = call(
                                client,
                                source,
                                wrong + ", 분납 선택\n일시납 신청 방법 안내",
                            ).json()["line"]
                            self.assertNotIn(wrong, line)
                            self.assertIn("분납 선택", line)
                            self.assertIn("일시납 신청 방법 안내", line)

    def test_method_corrections(self):
        with TestClient(app) as client:
            for speech, draft, required, blocked in [
                (
                    "민원인: 일시납 말고 분납할게요.",
                    "일시납 선택 및 분납 선택",
                    "분납 선택",
                    "일시납 선택",
                ),
                (
                    "민원인: 일시납은 안 할게요.",
                    "일시납으로 진행",
                    "",
                    "일시납으로 진행",
                ),
                (
                    "민원인: 일시납으로 해주세요.\n민원인: 아니요, 분납으로 바꿀게요.",
                    "일시납 선택\n분납 선택",
                    "분납 선택",
                    "일시납 선택",
                ),
                (
                    "민원인: 분납 말고 일시납으로 해 주세요.",
                    "분납 선택\n일시납 선택",
                    "일시납 선택",
                    "분납 선택",
                ),
                (
                    "민원인: 일시납은 안 할게요.",
                    "일시납 신청 방법 안내",
                    "일시납 신청 방법 안내",
                    None,
                ),
                ("화자 2: 분납은 싫어요.", "분납 선택", "", "분납 선택"),
            ]:
                with self.subTest(speech=speech):
                    line = call(client, speech, draft).json()["line"]
                    if required:
                        self.assertIn(required, line)
                    if blocked:
                        self.assertNotIn(blocked, line)

    def test_meaning_pairs(self):
        pairs = [
            (
                "민원인: 추납은 하겠습니다.",
                "민원인: 추납은 다음에 생각해 볼게요.",
                "추납 신청 결정",
            ),
            (
                "민원인: 분납으로 할게요.",
                "민원인: 분납으로 하면 이자가 붙나요?",
                "분납 선택",
            ),
            (
                "직원: 4월 15일에 출금됩니다.",
                "직원: 4월 15일에 출금일을 확인하세요.",
                "4월 15일 출금 예정",
            ),
            (
                "직원: 7월 17일까지 납부하세요.",
                "직원: 7월 17일까지 서류를 제출하세요.",
                "납부 기한 7월 17일",
            ),
            (
                "직원: 월 보험료는 12만 원이고 지원액은 4만 원입니다.",
                "직원: 월 보험료는 4만 원이고 지원액은 12만 원입니다.",
                "월 보험료 120,000원",
            ),
            (
                "민원인: 배우자와 같이 왔어요.",
                "민원인: 배우자는 집에 있어요.",
                "배우자 동반 내방",
            ),
        ]
        with TestClient(app) as client:
            for positive, negative, draft in pairs:
                with self.subTest(draft=draft):
                    self.assertIn(draft, call(client, positive, draft).json()["line"])
                    self.assertNotIn(
                        draft, call(client, negative, draft).json()["line"]
                    )

    def test_total_keeps_its_owner(self):
        source = (
            "직원: 어머니 한 분의 부양가족연금액을 적용해 접수합니다. "
            "기존 예상액은 월 92만 원, 추가액은 약 1만 7천 원, 합계는 월 약 93만 7천 원입니다."
        )
        quote = source.split(", ")[-1]
        with TestClient(app) as client:
            for alias in (
                "부양가족연금의 합계",
                "부양가족연금 총 지급액",
                "부양가족연금액",
            ):
                wrong = f"{alias} 월 약 93만 7천 원"
                fact = {
                    "text": wrong,
                    "quote": quote,
                    "source_id": "S1",
                    "kind": "안내",
                }
                for draft, facts in ((wrong, []), ("", [fact])):
                    with self.subTest(alias=alias, via_facts=bool(facts)):
                        result = call(client, source, draft, facts=facts)
                        self.assertEqual(result.status_code, 200)
                        line = result.json()["line"]
                        self.assertNotIn(wrong, line)
                        self.assertIn("월 합계 약 93만 7천 원 지급 예상", line)
                        self.assertIn("부양가족연금액 약 1만 7천 원 추가", line)
