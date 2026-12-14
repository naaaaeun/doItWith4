"""Reconcile high-impact draft phrases against the original staff statements."""

import re

from outcome_validation import (
    DATE_TOKEN,
    INVALIDATED,
    HISTORICAL,
    Statement,
    staff_notice,
    outcome_claims,
    statements,
    values,
)

VIRTUAL = re.compile(r"가상\s*계좌")
SEND_DONE = re.compile(
    r"발송\s*(?:완료|됨|함|됐|되었|했)|전송\s*(?:완료|함|했)|보내\s*(?:줌|줬|드림|드렸|주었)|보냈"
)
SEND_PENDING = re.compile(
    r"발송\s*(?:예정|할|하겠|해\s*드릴)|전송\s*예정|보내\s*(?:드릴|드리겠|줄|주겠)|송부\s*예정"
)
NEGATIVE = re.compile(r"아직|미발송|못\s*보냈|않았|않음|안\s*(?:했|됐|함)|전입니다")
DEBIT = re.compile(r"출금|인출")
CHECK = re.compile(r"확인|조회|점검")
CHECK_DATE = re.compile(
    r"(?:출금|인출)\s*(?:예정\s*)?(?:일|날짜)(?:에|에는)\s*(?:확인|조회|점검)"
)
CHECK_ONLY = re.compile(
    r"확인(?:해|하여|하겠|할|하세요|\s*가능)|조회(?:해|하겠|할|\s*가능)|점검"
)
HOLIDAY_FRONT = re.compile(r"(?:휴일|공휴일|주말).{0,20}(?:전|앞|직전)\s*영업일")
HOLIDAY_DELAY = re.compile(
    r"(?:휴일|공휴일|주말).{0,14}(?:연장|연기|지연|다음\s*영업일|뒤\s*영업일)\s*(?:지급\s*)?(?:안내(?:함)?)?"
)
POWER_OF_ATTORNEY = re.compile(
    r"(?:위임장|위임\s*서류|위임\s*확인\s*서류).{0,8}(?:없|미지참|미비)"
)
NON_ACCEPTANCE = re.compile(
    r"접수.{0,10}(?:하지\s*않|안\s*(?:됨|했|하)|불가|미진행)|미접수"
)


def dates(text):
    return {
        key: match.group()
        for match in DATE_TOKEN.finditer(text)
        for kind, key, *_ in values(Statement(match.group()))
        if kind == "date"
    }


def review_final_claims(record, evidence, sources, review_items=None):
    """Use source evidence to narrow a contradictory claim before formatting."""
    issues = {}
    debit_sources = []
    virtual_sources = []
    verification = {}
    debit_schedule = set()
    pending_send = None
    completed_send = False
    holiday_front = False
    proxy_no_acceptance = None
    debit_context = False
    for turn in statements("\n".join(sources.values())):
        text = turn.text
        if turn.role == "customer":
            debit_context = bool(DEBIT.search(text))
            continue
        if (
            not staff_notice(turn)
            or INVALIDATED.search(text)
            or HISTORICAL.search(text)
        ):
            continue
        if HOLIDAY_FRONT.search(text):
            holiday_front = True
        if turn.conditional:
            continue
        if POWER_OF_ATTORNEY.search(text) and NON_ACCEPTANCE.search(text):
            proxy_no_acceptance = turn.source
        elif proxy_no_acceptance and any(
            event == "acceptance" and status == "done"
            for event, status, *_ in outcome_claims(turn)
        ):
            proxy_no_acceptance = None
        if DEBIT.search(text):
            debit_sources.append(turn.source)
        if VIRTUAL.search(text):
            virtual_sources.append(turn.source)
            if SEND_PENDING.search(text):
                pending_send = turn.source
            if (
                SEND_DONE.search(text)
                and not NEGATIVE.search(text)
                and not SEND_PENDING.search(text)
            ):
                completed_send = True
        source_dates = dates(text)
        if (
            len(source_dates) == 1
            and CHECK_ONLY.search(text)
            and (DEBIT.search(text) or debit_context)
        ):
            verification.update(
                {key: (label, turn.source) for key, label in source_dates.items()}
            )
        elif (
            source_dates
            and DEBIT.search(text)
            and not (CHECK.search(text) or NEGATIVE.search(text))
        ):
            debit_schedule.update(source_dates)
        debit_context = bool(DEBIT.search(text))

    changed = False
    for field in ("request", "action", "category", "follow_up", "uncertainties"):
        original = record.get(field, "")
        kept = []
        field_changed = False
        for item in statements(original):
            text = item.text
            corrected = None
            source = None
            if not item.reported:
                if (
                    not completed_send
                    and VIRTUAL.search(text)
                    and SEND_DONE.search(text)
                    and not (SEND_PENDING.search(text) or NEGATIVE.search(text))
                ):
                    if pending_send:
                        corrected, source = (
                            "가상계좌 문자 발송 예정"
                            if "문자" in pending_send
                            else "가상계좌 발송 예정",
                            pending_send,
                        )
                    else:
                        corrected = "가상계좌 발송 상태 확인 필요"
                        issues[corrected] = (
                            text,
                            "가상계좌가 실제로 발송됐다는 직원 발언을 찾지 못했습니다.",
                            virtual_sources,
                        )
                elif CHECK_DATE.search(text):
                    matching = [
                        verification[key]
                        for key in dates(text)
                        if key in verification and key not in debit_schedule
                    ]
                    if len(matching) == 1:
                        label, source = matching[0]
                        corrected = (
                            f"{label} 새 계좌 출금일 확인 예정"
                            if "새 계좌" in text
                            else f"{label} 출금일 확인 예정"
                        )
                    elif not dates(text).keys() & debit_schedule:
                        corrected = "새 계좌 출금일 확인 필요"
                        issues[corrected] = (
                            text,
                            "출금일과 확인일을 구분할 근거가 부족합니다.",
                            debit_sources,
                        )
                elif holiday_front and HOLIDAY_DELAY.search(text):
                    # Only remove the contradictory calendar fragment.
                    corrected = HOLIDAY_DELAY.sub("", text).strip(" ,·.")
            if re.fullmatch(r"\d{5,}", text):
                corrected = ""
            if corrected is None:
                kept.append(text)
                continue
            field_changed = True
            if corrected:
                kept.append(corrected)
            if source and source not in evidence[field]:
                evidence[field].append(source)
        if field_changed:
            changed = True
            record[field] = "\n".join(dict.fromkeys(kept))
            if not kept:
                evidence[field] = []
    if (
        record.get("visit_status") == "대리내방"
        and proxy_no_acceptance
        and "action" in record
    ):
        seen = " ".join(record.values())
        additions = []
        if not re.search(r"위임\s*(?:장|서류|확인)", seen):
            additions.append("위임서류 필요")
        if not NON_ACCEPTANCE.search(seen):
            additions.append("당일 미접수")
        if additions:
            record["action"] = "\n".join(filter(None, [record["action"], *additions]))
            if proxy_no_acceptance not in evidence["action"]:
                evidence["action"].append(proxy_no_acceptance)
            changed = True
    if review_items is not None:
        review_items.extend(
            {
                "text": label,
                "original": original,
                "reason": reason,
                "evidence": list(dict.fromkeys(quotes)),
            }
            for label, (original, reason, quotes) in issues.items()
        )
    return ["원문과 대조해 일정 또는 처리 상태 문구를 정리했습니다."] if changed else []
