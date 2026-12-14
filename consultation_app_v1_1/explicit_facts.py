"""Recover specific facts only when their value and purpose are stated together."""

from collections import defaultdict
from dataclasses import dataclass
import re

from outcome_validation import (
    AMENDED,
    INVALIDATED,
    REPORTED,
    staff_notice,
    statements,
    superseded_values,
)
from record_policy import AMOUNT_TAIL, FULL_DATE, RELATIVE_DATE, normalize_amounts

AMOUNT = rf"(?:약\s*)?(?:[\d,]+\s*만\s*(?:{AMOUNT_TAIL}\s*)?|[\d,]+\s*)원"
COUNT = r"\d{1,3}\s*개월"
SCHEDULE_DATE = rf"(?:{FULL_DATE.pattern}|{RELATIVE_DATE.pattern})"
FINAL_DEBIT = re.compile(
    r"마지막\s*(?:보험료\s*)?출금\s*(?:예정\s*일|일)(?:은|이)?\s*(?P<date>"
    + SCHEDULE_DATE
    + r")"
)
DEBIT_CHECK = re.compile(
    r"(?P<date>"
    + SCHEDULE_DATE
    + r")(?:에)?\s*출금\s*(?:여부|내역)(?:를)?\s*확인\s*(?:할\s*수|가능)"
)
ACCOUNT_POLICY = re.compile(
    r"((?:다음\s*달|\d{1,2}\s*월분?)부터)\s*새\s*계좌(?:가|를)?\s*적용"
)
PREVIOUS_ACCOUNT = re.compile(
    r"이번\s*회차(?:는|에)?\s*기존\s*계좌(?:로\s*(?:적용|유지)|입니다)"
)
NOTICE_RULES = (
    (
        "work_income",
        r"(?:소득\s*기준\s*초과|일정\s*(?:소득|기준)(?:을)?\s*초과)(?:\s*시|하면)\s*연금액\s*감액\s*가능",
    ),
    ("divorce", r"이혼\s*(?:후|시)\s*요건\s*충족\s*시\s*분할연금\s*가능"),
    ("survivor", r"유족연금\s*수급권\s*발생\s*시\s*중복급여\s*조정\s*안내"),
    ("employment", r"취업\s*시\s*소득\s*변동\s*관련\s*문의\s*요청"),
)
DEBIT_DELAY = re.compile(
    r"(?:미출금(?:되면|\s*시)|출금(?:이)?\s*(?:안 되면|되지 않으면))\s*"
    r"(?:연금\s*)?지급(?:이)?\s*(한\s*달|1개월|다음\s*지급\s*회차까지)"
    r"\s*지연(?:될\s*수|\s*가능)"
)
CONFIRMED_PENSION_SUBMISSION = re.compile(
    r"(?:노령연금\s*청구|청구서)(?:는|를|가|을|만)?\s*(?:오늘\s*)?"
    r"접수(?:했|됐|되었습니다|합니다|\s*완료|까지\s*처리했)"
)
VISIT = r"재\s*방문|방문|다시\s*(?:방문|오)|다시\s*올"
VISIT_DATE = re.compile(
    r"(?P<date>"
    + FULL_DATE.pattern
    + r"|"
    + RELATIVE_DATE.pattern
    + r")(?:에|로)?[^.!?。]{0,35}?(?:"
    + VISIT
    + r")"
)
PENSION_MONTH = re.compile(
    r"(?:예상|예정)\s*(?:월\s*)?(?:연금(?:액)?|지급액)(?:은|이|를)?\s*(" + AMOUNT + r")"
)
FIRST_PAYMENT = re.compile(
    r"(?:첫\s*지급|최초\s*지급)\s*(?:예정)?\s*(?:일|날짜)(?:은|이)?\s*"
    r"(" + FULL_DATE.pattern + r")"
)
FAMILY = re.compile(
    r"(배우자|남편|아내|부모님|어머니|아버지|자녀|딸|아들)\s*(1\s*명|한\s*명|한\s*분)"
    r"(?:의)?\s*부양\s*가족\s*연금액?(?:을|은|이)?\s*(?:적용|가산)"
)
FAMILY_EXTRA = re.compile(
    r"(?:추가액|가산액|추가\s*지급액)(?:은|이)?\s*(" + AMOUNT + r")"
)
FAMILY_TOTAL = re.compile(
    r"(?:월\s*)?(?:합계|총\s*(?:지급액|연금액)|총액)(?:은|는|이|가)?\s*(?:월\s*)?("
    + AMOUNT
    + r")"
)
CONTRIBUTION_MONTHLY = re.compile(
    r"(?:월\s*보험료|산정\s*기준\s*(?:월\s*)?보험료|(?:추납\s*)?기준\s*월\s*보험료)"
    r"(?:은|는|이|가)?\s*(?:정확히\s*)?(" + AMOUNT + r")"
)
PREMIUM_EFFECTIVE = re.compile(
    r"월\s*보험료(?:는|가)?\s*(?P<amount>" + AMOUNT + r")(?:은|는|이|가)?\s*"
    r"(?P<period>(?:\d{1,2}\s*월분?|다음\s*달|이번\s*달)부터)\s*적용\s*예정"
)
CATCH_UP = re.compile(
    r"(?:추납|추후\s*납부)(?:할\s*수\s*있는|\s*가능(?:한)?)?\s*"
    r"(?:한도|기간|개월\s*수)?(?:은|는|이|가)?\s*(?:최대\s*)?(" + COUNT + r")"
)
APPROX_TOTAL = re.compile(
    r"(?:납부\s*)?총액(?:은|이)?\s*(?:아직\s*)?(?:확정\s*전(?:이고|이며)?\s*)?"
    r"(?:예상(?:으로|은|액은)?\s*)(?P<amount>" + AMOUNT + r")"
)
MAX_INSTALLMENTS = re.compile(r"최대\s*(\d{1,3}\s*회)\s*(?:까지\s*)?(?:분할|나눠)")
ACCOUNT_SEND = re.compile(
    r"가상\s*계좌[^.!?。]{0,30}(?:문자로\s*)?(?:보내\s*드릴|발송할|발송\s*예정)"
)
CONTRIBUTION_RESUME = re.compile(
    r"(\d{1,2}\s*월분부터)\s*(?:보험료를?\s*)?다시\s*납부하려"
)
FARM_REGISTRY = re.compile(
    r"(?:농업)?경영체\s*등록(?:은|이)?\s*(?:되어\s*있|돼\s*있|했)"
)
FARM_SUBSIDY = re.compile(
    r"(?:지원\s*예상액|예상\s*지원액)(?:은|이)?\s*(" + AMOUNT + r")"
)
NO_APPLICATION_OR_PAYMENT = re.compile(
    r"(?:오늘(?:은)?\s*)?신청(?:하거나|이나|과|\s*접수나|\s*및)\s*납부"
    r"(?:한\s*(?:건|것은?)|는|가)?\s*없"
)
UNPROCESSED_CHANGE = re.compile(
    r"(?:오늘(?:은)?|당일)[^.!?。]{0,32}변경\s*처리(?:는|가|를)?\s*(?:없|안\s*했|하지\s*않)"
)
DECLARED_FOLLOWUP = re.compile(
    r"다음\s*조치는\s*(.{4,35}?)(?:입니다|예정입니다)[.。]?$"
)
FOLLOWUP_PAPER = re.compile(
    r"(휴직\s*확인서|폐업\s*확인\s*자료|퇴직\s*확인\s*자료|소득\s*중단\s*확인\s*자료)"
    r"(?:을|를)?\s*(?:챙|지참|준비)"
)
STAFF_CONTACT = re.compile(
    r"(?P<date>" + SCHEDULE_DATE + r")까지\s*(?P<task>[가-힣0-9 ()·\s]{0,65}?)"
    r"(?P<channel>전화|문자|회신|연락)(?:를|을)?\s*(?:드리겠습니다|하겠습니다|드릴\s*예정|할\s*예정)"
)
VISIT_TASK = re.compile(
    r"(?:방문해서|방문\s*후)\s*([가-힣0-9 ()·\s]{3,48}?)"
    r"(?:하겠습니다|할게요|하려고요)"
)
CUSTOMER_FOLLOWUP = re.compile(
    r"^(?:네[,]?\s*)?(?P<plan>[가-힣0-9 ()·\s]{4,55}?"
    r"(?:재문의|재통화|다시\s*(?:조회|연락)|상세\s*상담))하겠습니다[.。]?$"
)
TITLE_ONLY = re.compile(
    r"^(?:청구서\s*접수\s*상태|신청\s*상태|고객의\s*최종\s*선택|"
    r"예상\s*월\s*지급액|첫\s*지급\s*예정일|산정\s*기준\s*월\s*보험료|"
    r"(?:부양\s*가족\s*연금\s*)?(?:추가액|총액)|월\s*지급액\s*총합|"
    r"지급일|재방문\s*예정일)(?:\s*(?:안내(?:함)?|확인))?[.。]?$"
)


@dataclass(frozen=True)
class Fact:
    value: str
    text: str
    source: str
    marker: str


def numeric_key(text):
    return re.sub(r"[\s,]+", "", normalize_amounts(text))


def concise_recovered_action(action):
    seen = set()
    retained = []
    for clause in action.splitlines():
        if TITLE_ONLY.fullmatch(clause.strip()):
            continue
        if match := CONTRIBUTION_MONTHLY.search(clause):
            before = clause[: match.start()].strip()
            after = clause[match.end() :].strip()
            if re.fullmatch(
                r"(?:현재|정확한)?\s*(?:추납\s*)?(?:기준)?", before
            ) and re.fullmatch(r"(?:입니다|이다|안내(?:함)?|기준|임)?[.。]?", after):
                price = numeric_key(match[1])
                if price in seen:
                    continue
                seen.add(price)
        retained.append(clause)
    return "\n".join(retained)


def recover_explicit_facts(record, evidence, sources):
    """Add narrowly grounded facts after discarding invalid draft assertions."""
    entries = defaultdict(list)
    for item in statements("\n".join(sources.values())):
        if INVALIDATED.search(item.text):
            continue
        if item.role == "customer" and not REPORTED.search(item.text):
            if match := CUSTOMER_FOLLOWUP.fullmatch(item.text):
                value = match["plan"]
                entries["customer_followup"].append(
                    Fact(value, f"{value} 예정", item.source, r".")
                )
            if match := FOLLOWUP_PAPER.search(item.text):
                value = match[1]
                entries["followup_paper"].append(
                    Fact(value, f"{value} 준비 예정", item.source, r".")
                )
            if match := CONTRIBUTION_RESUME.search(item.text):
                value = match[1]
                entries["resume"].append(
                    Fact(value, f"{value} 보험료 납부 재개 요청", item.source, r"납부")
                )
            if FARM_REGISTRY.search(item.text):
                entries["farm_registry"].append(
                    Fact(
                        "경영체 등록",
                        "경영체 등록 상태를 민원인이 진술",
                        item.source,
                        r"등록",
                    )
                )
        if staff_notice(item) and not item.conditional:
            if match := PREMIUM_EFFECTIVE.search(item.text):
                value = match["period"]
                amount = match["amount"]
                entries["premium_effective"].append(
                    Fact(
                        value,
                        f"월 보험료 {amount} {value} 적용 예정",
                        item.source,
                        r"보험료.*적용",
                    )
                )
            if match := APPROX_TOTAL.search(item.text):
                value = match["amount"]
                entries["estimated_total"].append(
                    Fact(
                        value,
                        f"예상 총액 {value} 안내",
                        item.source,
                        r"총액|총납부",
                    )
                )
            if match := FARM_SUBSIDY.search(item.text):
                value = match[1]
                entries["subsidy"].append(
                    Fact(
                        value, f"보험료 지원 예상액 {value} 안내", item.source, r"지원"
                    )
                )
            if match := DECLARED_FOLLOWUP.search(item.text):
                value = match[1]
                entries["next_action"].append(
                    Fact(value, f"{value} 예정", item.source, r".")
                )
            for key, pattern, template, marker in (
                (
                    "pension",
                    PENSION_MONTH,
                    "예상 월 지급액 {value} 안내",
                    r"예상|지급액|연금액",
                ),
                ("first", FIRST_PAYMENT, "{value} 첫 지급 예정", r"첫지급|최초지급"),
                ("premium", CONTRIBUTION_MONTHLY, "월 보험료 {value} 안내", r"보험료"),
                (
                    "installments",
                    MAX_INSTALLMENTS,
                    "최대 {value} 분할납부 가능 안내",
                    r"최대|가능",
                ),
            ):
                if match := pattern.search(item.text):
                    value = match[1]
                    entries[key].append(
                        Fact(value, template.format(value=value), item.source, marker)
                    )
            if match := CATCH_UP.search(item.text):
                if "가능" in match[0] or "최대" in match[0]:
                    value = match[1]
                    entries["months"].append(
                        Fact(
                            value,
                            f"추납 {value} 가능 안내",
                            item.source,
                            r"(?:추납|추후납부).*(?:가능|최대)",
                        )
                    )
            if match := FAMILY.search(item.text):
                person = match[1]
                entries["dependent"].append(
                    Fact(
                        person,
                        f"{person} 1명 부양가족연금액 적용",
                        item.source,
                        r"(?:1명|한명|한분).*부양가족연금|부양가족연금.*(?:1명|한명|한분)",
                    )
                )
                for key, pattern, template, marker in (
                    (
                        "extra",
                        FAMILY_EXTRA,
                        "부양가족연금액 {value} 추가",
                        r"추가|가산",
                    ),
                    (
                        "total",
                        FAMILY_TOTAL,
                        "월 합계 {value} 지급 예상",
                        r"합계|총액|총지급액",
                    ),
                ):
                    if amount := pattern.search(item.source):
                        value = amount[1]
                        entries[key].append(
                            Fact(
                                value, template.format(value=value), item.source, marker
                            )
                        )
        if staff_notice(item):
            if NO_APPLICATION_OR_PAYMENT.search(item.text):
                entries["no_payment"].append(
                    Fact(
                        "납부",
                        "신청·납부 없음",
                        item.source,
                        r"납부(?:한건|한것|는|가)?(?:없|하지않)",
                    )
                )
            if match := STAFF_CONTACT.search(item.text):
                date = match["date"]
                task = match["task"].strip()
                channel = match["channel"]
                entries["staff_contact"].append(
                    Fact(
                        date,
                        " ".join(
                            filter(None, (f"{date}까지", task, f"{channel} 예정"))
                        ),
                        item.source,
                        re.escape(channel) + r".*(?:예정|하기로|하겠)",
                    )
                )
            if UNPROCESSED_CHANGE.search(item.text):
                entries["change_pending"].append(
                    Fact("변경 처리", "당일 변경 처리 없음", item.source, r"없|않|안했")
                )
            if match := ACCOUNT_POLICY.search(item.text):
                value = match[1]
                entries["new_account"].append(
                    Fact(
                        value,
                        f"{value} 새 계좌 적용 예정",
                        item.source,
                        r"새계좌.*적용|적용.*새계좌",
                    )
                )
            if PREVIOUS_ACCOUNT.search(item.text):
                entries["previous_account"].append(
                    Fact(
                        "기존 계좌",
                        "이번 회차 기존 계좌 적용",
                        item.source,
                        r"(?:이번회차.*기존계좌|기존계좌.*이번회차)",
                    )
                )
            for key, pattern in NOTICE_RULES:
                if match := re.search(pattern, item.text):
                    entries[key].append(Fact(match[0], match[0], item.source, r"."))
            for key, pattern, template, marker in (
                (
                    "debit_date",
                    FINAL_DEBIT,
                    "{value} 마지막 보험료 출금 예정",
                    r"출금.*예정|예정.*출금",
                ),
                (
                    "debit_check",
                    DEBIT_CHECK,
                    "{value} 출금 여부 확인 가능",
                    r"출금.*확인|확인.*출금",
                ),
                (
                    "debit_delay",
                    DEBIT_DELAY,
                    "미출금 시 지급 {value} 지연 가능",
                    r"(?:미출금|출금되지않).*(?:지연|밀림)",
                ),
            ):
                if match := pattern.search(item.text):
                    value = match["date"] if "date" in match.re.groupindex else match[1]
                    entries[key].append(
                        Fact(value, template.format(value=value), item.source, marker)
                    )
            if CONFIRMED_PENSION_SUBMISSION.search(item.text) and not item.conditional:
                entries["pension_submission"].append(
                    Fact(
                        "접수",
                        "청구서 접수 완료",
                        item.source,
                        r"노령연금청구.*접수|청구서.*접수(?:완료|함|됨|됐다|되었다)",
                    )
                )
        if staff_notice(item) and ACCOUNT_SEND.search(item.text):
            mode = " 문자" if "문자" in item.text else ""
            entries["account"].append(
                Fact(
                    "가상계좌",
                    f"가상계좌{mode} 발송 예정",
                    item.source,
                    r"발송될|보내드릴|보내드리겠|예정",
                )
            )
        if not item.text.endswith("?") and (match := VISIT_DATE.search(item.text)):
            committed = (
                item.role == "customer" and re.search(r"겠|올게|오겠|할게", item.text)
            ) or (
                staff_notice(item)
                and re.search(r"정정|확정|방문으로\s*안내", item.text)
            )
            if committed:
                value = match["date"]
                if task := VISIT_TASK.search(item.text):
                    text = task[1].strip()
                    entries["visit_task"].append(
                        Fact(text, f"재방문 시 {text} 예정", item.source, r".")
                    )
                entries["visit"].append(
                    Fact(
                        value,
                        f"{value} 재방문 예정",
                        item.source,
                        r"재방문|다시방문|다시오",
                    )
                )
    blocked_money = superseded_values(sources)
    all_values = [
        numeric_key(part) for field in record.values() for part in field.splitlines()
    ]
    for key, options in entries.items():
        # If several statements attach different values, avoid inferring a
        # replacement except where the employee explicitly corrected it.
        unique = {numeric_key(fact.value): fact for fact in options}
        if len(unique) > 1:
            corrected = [fact for fact in options if AMENDED.search(fact.source)]
            if len({numeric_key(fact.value) for fact in corrected}) != 1:
                continue
            fact = corrected[-1]
        else:
            fact = next(iter(unique.values()))
        value = numeric_key(fact.value)
        if value in blocked_money or any(
            re.search(r"(?<!\d)" + re.escape(value), part)
            and re.search(fact.marker, part)
            for part in all_values
        ):
            continue
        current = record["action"]
        if current in {"확인 필요", "주요 안내 내용 확인 필요"}:
            current = ""
        record["action"] = "\n".join(filter(None, (current, fact.text)))
        if fact.source not in evidence["action"]:
            evidence["action"].append(fact.source)
        all_values.append(numeric_key(fact.text))

    record["action"] = concise_recovered_action(record["action"])
