"""Bind selected high-impact claims to the operation or amount in the source."""

import re

from outcome_validation import INVALIDATED, staff_notice, statements
from record_policy import MONEY, normalize_amounts

MONEY_ROLE = re.compile(
    r"(?P<total>(?:전체|총)\s*(?:월\s*)?보험료)"
    r"|(?P<share>(?:본인|가입자)(?:이|가|의)?\s*(?:실제\s*)?"
    r"(?:부담(?:할|금|액|하는)?|납부(?:할|하는|\s*예정)?)(?:\s*보험료|\s*금액)?)"
    r"|(?P<estimate>지원\s*(?:예상액|예정액)|예상\s*지원(?:액|금))"
    r"|(?P<support>지원\s*(?:금액|액|금))"
)
REAL_SUBMISSION = re.compile(r"재\s*접수|다시\s*(?:접수|제출)|재\s*제출")
VERIFY_SUBMISSION = re.compile(
    r"(?:접수|제출)\s*(?:여부|내역|기록|이력).{0,12}(?:확인|조회|대조)"
)
ASSERTED_ACTION = re.compile(r"안내|예정|요청|완료|하기로|필요|조치|해야")
OPEN_ACTION = re.compile(r"여부|가능한지|필요한지|문의|검토|확인")


def money_claims(text):
    previous = 0
    for amount in MONEY.finditer(text):
        prefix = text[previous : amount.start()]
        labels = list(MONEY_ROLE.finditer(prefix))
        if labels:
            role = labels[-1].lastgroup
            approximate = re.search(r"(?:약|대략)\s*$", prefix)
            value = normalize_amounts(amount[0]).replace(",", "")
            yield role, value, ("약 " if approximate else "") + amount[0]
        previous = amount.end()


def protect_consequential_facts(record, evidence, sources):
    notices = [
        item
        for item in statements("\n".join(sources.values()))
        if staff_notice(item)
        and not item.conditional
        and not INVALIDATED.search(item.text)
    ]
    money = {}
    for item in notices:
        for role, value, display in money_claims(item.text):
            money.setdefault((role, value), (display, item.source))

    verify_only = any(
        VERIFY_SUBMISSION.search(item.text) for item in notices
    ) and not any(REAL_SUBMISSION.search(item.text) for item in notices)
    changed = False
    for field in ("request", "action", "follow_up", "uncertainties"):
        kept = []
        field_changed = False
        for item in statements(record.get(field, "")):
            replace = []
            for role, value, _ in money_claims(item.text):
                if (role, value) in money:
                    continue
                wrong_role = role == "share" and ("total", value) in money
                wrong_status = role == "support" and ("estimate", value) in money
                if wrong_role or wrong_status:
                    original = "total" if wrong_role else "estimate"
                    label = "전체 월 보험료" if wrong_role else "지원 예상액"
                    display, source = money[original, value]
                    replace.append(f"{label} {display}")
                    if source not in evidence[field]:
                        evidence[field].append(source)
            fabricated = (
                verify_only
                and REAL_SUBMISSION.search(item.text)
                and ASSERTED_ACTION.search(item.text)
                and not OPEN_ACTION.search(item.text.split("및")[-1])
                and not item.reported
                and not re.search(r"불만|민원인\s*진술", item.text)
            )
            if replace or fabricated:
                changed = True
                field_changed = True
                kept.extend(replace)
            else:
                kept.append(item.text)
        if field_changed:
            record[field] = "\n".join(dict.fromkeys(kept))
    return (
        ["원문의 금액 용도 또는 접수 상태와 다른 내용을 수정했습니다."]
        if changed
        else []
    )
