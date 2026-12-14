"""Validate high-impact draft claims against the selected transcript."""

from dataclasses import dataclass
import re

from record_policy import FULL_DATE, MONEY, MONTHS, RELATIVE_DATE, normalize_amounts

STAFF = {"직원", "상담직원", "상담원", "담당자", "상담자"}
CUSTOMER = {"고객", "민원인", "신청인", "방문자"}
SENTENCE = re.compile(r"\n+|\s+/\s+|;\s*|(?<=[.!?。])\s+|(?<=[가-힣])\.(?=[가-힣])")
CONDITION = re.compile(
    r"비교|가정|경우|(?:하|되|이|으|리|지)면|한다면|일\s*때|했을\s*때|"
    r"인상\s*시|(?:두|2)\s*배\s*(?:기준|납부\s*시)|예시|시뮬레이션"
)
# Each group represents a different purpose for a value or an operation.
ALTERNATIVE = re.compile(r"비교|가정|예시|시뮬레이션|(?:두|2)\s*배|인상|올리면|늘리면")
ACCEPTED_OFFER = re.compile(r"그\s*조건대로|그대로\s*(?:신청|접수)|그\s*금액으로")
FINAL_AMOUNT = re.compile(r"최종|확정")
AMOUNT_CHANGE = re.compile(
    r"(?P<change_from>\d[\d,]*원)(?:에서|부터)\s*(?P<change_to>\d[\d,]*원)(?:으로|까지|로)"
)
ESTIMATE = re.compile(r"약\s*\d|예상|확정\s*전|미확정|추정|정도")
TOPICS = {
    "pension": r"(?:예상|예정)\s*연금(?:\s*액)?|연금\s*(?:예상\s*액|수령\s*액|지급\s*액|액)",
    "premium": r"(?:월\s*|현재\s*)?보험료|기준\s*보험료",
    "total": r"납부\s*(?:금액|총액|예상액)|총\s*(?:납부액|금액|액)|납부액|일시납\s*총액|총(?=\s*(?:약\s*)?\d)",
    "dependent": r"부양\s*가족\s*(?:연금(?:액)?|수당)",
    "income": r"근로\s*소득|기준\s*소득\s*월액|월\s*소득",
}
EVENTS = {
    "rectification": r"정정|오류\s*수정|잘못된\s*내역\s*수정",
    "change": r"변경|교체",
    "debit": r"출금|인출",
    "acceptance": r"접수|신청\s*(?:제출|처리)|청구서\s*(?:제출|처리)|신청(?=\s*(?:[이가은는]?\s*완료|했|[은는]?\s*없))",
    "payment": r"(?<!미)납부|입금|이체|수납|미납",
    "delivery": r"발송|전송|보내|보냈|송부",
    "approval": r"승인|인가",
    "rejection": r"반려|거절",
    "pension_payment": r"지급|수령",
    "contact": r"전화|연락|회신|문자(?:드릴|로\s*안내)",
}
EVENT_PRIORITY = (
    "rectification",
    "change",
    "debit",
    "acceptance",
    "delivery",
    "approval",
    "rejection",
    "pension_payment",
    "contact",
    "payment",
)
NEGATIVE = re.compile(
    r"안\s*(?:했|됐|되|함|하)|하지\s*않|되지\s*않|이루어지지\s*않|이뤄지지\s*않|진행되지\s*않|"
    r"처리된\s*[^.!?]{0,12}없|(?:처리|신청|접수|납부|입금|이체|출금|발송|지급)(?:[은는이가])?\s*없|"
    r"미처리|미접수|미출금|미지급|미납\s*처리|미완료|불발|누락됨|미반영|못\s*(?:했|함|했음)"
)
PENDING = re.compile(
    r"예정|추후|하기로|해\s*드릴|하실|보내\s*드릴|확인\s*(?:필요|하겠|후)|겠습니다|할\s*게"
)
COMPLETED = re.compile(
    r"완료|처리됨|적용됨|했습니다|하셨습니다|했어요|했(?:고|음|다|습니다|으며)|"
    r"^\s*됨|됐|되었|이루어졌|반영됨|처리\s*함|접수\s*함|발송\s*함|출금\s*함|"
    r"신청\s*함|납부\s*함|지급\s*함|승인\s*함|반려\s*함|거절\s*함|보냈|"
    r"(?:접수|전송|발송)\s*됨|센터\s*등록\s*함"
)
REPORTED = re.compile(
    r"들었|들었다|안내받|말씀하신|주장|민원인\s*(?:진술|설명)|고객\s*진술"
)
REPORTED_PREFIX = re.compile(
    r"^(?:민원인|고객)(?:의)?\s*(?:진술|주장|설명)(?:\s*[:：—–-])?"
)
REQUEST = re.compile(r"해\s*(?:주|달라)|요청|문의|가능|할까요|되나요|맞나요|부탁|\?")
FOLLOW_UP_ACTOR = re.compile(
    r"(직원|담당자|상담원|민원인|고객|신청인)(?:이|가|께서)\s*"
)
FOLLOW_UP = re.compile(r"확인\s*예정|확인해\s*주|확인\s*요청|연락|회신|전화")
AMENDED = re.compile(r"정정|정확한|다시\s*(?:안내|확인)|최종\s*(?:확인|안내)")
INVALIDATED = re.compile(r"잘못|틀렸|오독|착오|정정\s*전|취소(?:한|했)|전에\s*말한")
REJOIN = re.compile(
    r"재\s*가입\s*(?:예정|완료|접수|하기로|확정)|다시\s*가입\s*(?:신청|예정|완료)"
)
DISPUTED_ASSERTIONS = (
    re.compile(
        r"(?:이전|지난번|기존|종전).{0,22}(?:오늘|이번|금일|현재).{0,22}(?:금액|안내액|고지액|액수)(?:이|은)?\s*(?:다르|달라|달랐|불일치|차이)"
    ),
    re.compile(
        r"(?:(?:회신|답변|안내|처리)\s*)?(?:기한|예정일|약속일)(?:을|이|의|보다)?\s*(?:이미\s*)?(?:지남|넘(?:겼|겨|김|긴|기|었)|지났|지난|경과|초과|늦)"
    ),
    re.compile(r"(?:서류|자료).{0,15}재\s*제출.{0,12}(?:요구했|요청했|통지했)"),
)
EXISTING_DEBIT = re.compile(r"기존\s*계좌.{0,12}출금")
HISTORICAL = re.compile(r"지난\s*달|이전\s*회차|과거|종전|예전에|작년에")
SUBJECT = re.compile(r"기존\s*계좌|새\s*계좌|신규\s*계좌|배우자|대리인|본인")
PARTIAL_CHOICE = re.compile(r"나머지.{0,20}납부.{0,12}(?:않|안\s*하)")
DEADLINE = re.compile(r"기한|까지|말일|이내|마감")
MONTH_TOPICS = {
    "catch_up": r"추납|추후\s*납부",
    "pension_claim": r"노령\s*연금|지급\s*청구|청구\s*(?:기간|개월)",
    "arrears": r"미납",
}
MONTH_TOPIC = re.compile(
    "|".join(f"(?P<{key}>{pattern})" for key, pattern in MONTH_TOPICS.items())
)
DATE_TOKEN = re.compile(
    FULL_DATE.pattern
    + "|"
    + RELATIVE_DATE.pattern
    + r"|(?<!\d)\d{1,2}월\s*\d{1,2}일|(?:다음|이번|지난)\s*(?:달|주)|(?<!\d)\d{1,2}\s*일"
)
TOPIC_TOKEN = re.compile(
    "|".join(f"(?P<{key}>{pattern})" for key, pattern in TOPICS.items())
)
EVENT_TOKEN = re.compile(
    "|".join(f"(?P<{key}>{EVENTS[key]})" for key in EVENT_PRIORITY)
)
VALUE_TOKEN = re.compile(
    f"(?P<money>{MONEY.pattern})|(?P<months>{MONTHS.pattern})|(?P<date>{DATE_TOKEN.pattern})"
)


@dataclass(frozen=True)
class Statement:
    text: str
    role: str = ""
    source: str = ""

    @property
    def conditional(self):
        return bool(CONDITION.search(self.text))

    @property
    def reported(self):
        return self.role == "customer" or bool(REPORTED.search(self.text))


def statements(text):
    for line in text.splitlines():
        label, separator, speech = (
            line.partition("：")
            if "：" in line and ":" not in line
            else line.partition(":")
        )
        role = (
            "staff"
            if label.strip() in STAFF
            else "customer"
            if label.strip() in CUSTOMER
            else ""
        )
        if not role and not re.fullmatch(
            r"(?:화자|참석자)\s*[\w가-힣]+", label.strip()
        ):
            separator = ""
        for clause in SENTENCE.split(speech if separator else line):
            if clause.strip():
                yield Statement(clause.strip(), role, line.strip())


def closest(tokens, value):
    if not tokens:
        return ""
    token = min(
        tokens,
        key=lambda item: (
            max(value.start() - item.end(), item.start() - value.end(), 0)
            + (6 if item.start() > value.end() else 0)
        ),
    )
    return token.lastgroup


def values(statement):
    text = normalize_amounts(statement.text)
    topics, events = list(TOPIC_TOKEN.finditer(text)), list(EVENT_TOKEN.finditer(text))
    for match in VALUE_TOKEN.finditer(text):
        kind = match.lastgroup
        value = re.sub(r"\s|,", "", match[0])
        if kind == "date" and FULL_DATE.fullmatch(match[0]):
            value = ".".join(
                str(int(number)) for number in re.findall(r"\d+", match[0])
            )
        topic = closest(topics if kind == "money" else events, match)
        if (
            kind == "money"
            and topic in {"", "total"}
            and re.search(r"(?:^|[,，]\s*|\s)(?:현재\s*)?월\s*$", text[: match.start()])
        ):
            topic = "premium"
        if kind == "date" and FOLLOW_UP.search(text):
            topic = (
                "contact" if EVENT_TOKEN.search(text) or DEADLINE.search(text) else ""
            )
        purpose = ""
        if kind == "months":
            explicit_topic = closest(list(MONTH_TOPIC.finditer(text)), match)
            if re.search(r"최대|가능", text):
                purpose = "eligible"
            if explicit_topic:
                purpose = f"{purpose}:{explicit_topic}"
        if kind == "date" and DEADLINE.search(text):
            purpose = "deadline"
        yield kind, value, topic, purpose


def subject_of(text):
    match = SUBJECT.search(text)
    if not match:
        return ""
    subject = re.sub(r"\s", "", match[0])
    return "새계좌" if subject == "신규계좌" else subject


def follow_up_actor(statement):
    if match := FOLLOW_UP_ACTOR.search(statement.text):
        return "staff" if match[1] in STAFF else "customer"
    if re.search(
        r"(?:전화|연락|회신)(?:해|드리|하)\s*(?:드리|겠습니다|기로)", statement.text
    ):
        return statement.role
    return ""


def outcome_claims(statement):
    text = statement.text
    # Keep corrections, contrasts and sequential actions in distinct scopes.
    for clause in re.split(
        r"(?<!\d)[,，]\s*|[.。]\s+|\s+(?:하지만|다만|반면|그런데)\s+", text
    ):
        for match in EVENT_TOKEN.finditer(clause):
            event = match.lastgroup
            tail = clause[match.end() : match.end() + 45]
            # The next real operation begins a new predicate. Consecutive object
            # words like '신청 접수' refer to the same predicate.
            if next_event := EVENT_TOKEN.search(tail, 1):
                tail = tail[: next_event.start()]
            scope = match[0] + tail
            if not tail.strip() and re.search(
                r"(?:당일|오늘)\s*$", clause[: match.start()]
            ):
                continue
            if re.search(
                r"확인되지|확인\s*불가|알\s*수\s*없|확인해야|(?:문의|요청)[.。 ]*$",
                scope,
            ):
                continue
            if PARTIAL_CHOICE.search(clause) and event == "payment":
                status = "declined"
            elif re.search(r"(?:취소|철회)(?:함|했|됨|되었|됐)", scope):
                status = "cancelled"
            elif NEGATIVE.search(scope):
                status = "not_done"
            elif event in {"acceptance", "delivery"} and re.search(
                r"(?:했|됐|함|됨|완료)\s*[은는]\s*(?:바|적)\s*없", scope
            ):
                status = "not_done"
            elif PENDING.search(scope) or (
                event == "debit" and re.search(r"출금(?:이)?\s*됩니다", scope)
            ):
                status = "pending"
            elif re.search(r"해\s*(?:주|달라)|할까요|되나요|맞나요|[?]", scope):
                continue
            elif COMPLETED.search(tail) or re.search(
                r"출금\s*(?:중|되고\s*있|진행)", scope
            ):
                status = "done"
            elif (
                event in {"acceptance", "delivery"}
                and re.search(r"(?:으로|기준으로)\s*$", clause[: match.start()])
                and not tail.strip()
            ):
                status = "done"
            else:
                continue
            yield event, status, bool(HISTORICAL.search(clause)), subject_of(clause)


def staff_notice(item: Statement):
    return item.role != "customer" and not item.reported and not item.text.endswith("?")


def superseded_values(sources):
    source = list(statements("\n".join(sources.values())))
    # A value identified as erroneous in the same clause is not valid by
    # mere appearance. Reuse it only when explicitly restored as correct.
    invalid_money = set()
    valid_money = set()
    for item in source:
        if not staff_notice(item):
            continue
        values = {
            re.sub(r"[\s,]+", "", normalize_amounts(match[0]))
            for match in MONEY.finditer(item.text)
        }
        if INVALIDATED.search(item.text):
            invalid_money.update(values)
        elif AMENDED.search(item.text):
            valid_money.update(values)
    return invalid_money - valid_money


def replaced_visit_dates(source_statements):
    proposed = set()
    committed = set()
    amended = set()
    for item in source_statements:
        if not re.search(r"방문|다시\s*(?:오|올)", item.text):
            continue
        dates = {value for kind, value, _, _ in values(item) if kind == "date"}
        if staff_notice(item) and AMENDED.search(item.text):
            amended.update(dates)
        elif item.text.endswith("?"):
            proposed.update(dates)
        elif REPORTED.search(item.text) is None and re.search(
            r"가겠|오겠|방문하겠|방문할게|갈게|올게", item.text
        ):
            committed.update(dates)
    return proposed - committed - amended if len(amended) == 1 else set()


def protect_critical_outcomes(record, evidence, sources):
    """Withhold high-impact claims unless the transcript supports their scope."""
    source_statements = list(statements("\n".join(sources.values())))
    blocked_money = superseded_values(sources)
    replaced_dates = replaced_visit_dates(source_statements)
    stated_changes = {
        match.groups()
        for item in source_statements
        for match in AMOUNT_CHANGE.finditer(normalize_amounts(item.text))
    }
    source_values = [
        (fact, item) for item in source_statements for fact in values(item)
    ]
    accepted_sources = {
        previous.source
        for previous, current in zip(source_statements, source_statements[1:])
        if previous.role == "staff"
        and current.role == "customer"
        and ACCEPTED_OFFER.search(current.text)
        and not ALTERNATIVE.search(previous.source)
    }
    # The customer may accept or decline a proposed action, but cannot
    # establish that the server or counselor performed it.
    source_choices = {
        fact[:3]
        for item in source_statements
        if item.role == "customer" and not REPORTED.search(item.text)
        for fact in outcome_claims(item)
        if fact[1] == "declined"
    }
    source_outcomes = [
        (fact, item)
        for item in source_statements
        if not item.reported and not item.conditional
        for fact in outcome_claims(item)
    ]
    rejoin_stated = any(
        REJOIN.search(item.text) for item in source_statements if not item.reported
    )
    existing_debit_stated = any(
        fact[0] == "debit" and fact[3] == "기존계좌" for fact, _ in source_outcomes
    )
    warnings = set()
    for field, draft in record.items():
        if field == "visit_status":
            continue
        kept = []
        for candidate in statements(draft):
            attributed = bool(REPORTED_PREFIX.match(candidate.text))
            blocked = any(
                match.groups() not in stated_changes
                for match in AMOUNT_CHANGE.finditer(normalize_amounts(candidate.text))
            )
            blocked |= bool(REJOIN.search(candidate.text)) and not rejoin_stated
            if "complaint_reason" in record and not attributed:
                for dispute in DISPUTED_ASSERTIONS:
                    if dispute.search(candidate.text):
                        alleged = any(
                            item.reported and dispute.search(item.text)
                            for item in source_statements
                        )
                        verified = any(
                            staff_notice(item)
                            and dispute.search(item.text)
                            and not item.conditional
                            for item in source_statements
                        )
                        blocked |= alleged and not verified
            if EXISTING_DEBIT.search(candidate.text) and not attributed:
                if not re.search(r"확인|조회|문의|요청|출금일", candidate.text):
                    blocked |= not existing_debit_stated
            for kind, value, topic, purpose in values(candidate):
                matches = [
                    (source_fact, item)
                    for source_fact, item in source_values
                    if source_fact[:2] == (kind, value)
                ]
                if kind == "money":
                    blocked |= value in blocked_money
                    compatible = [
                        item
                        for fact, item in matches
                        if not topic or not fact[2] or topic == fact[2]
                    ]
                    if not compatible:
                        blocked = True
                    elif not candidate.conditional and all(
                        item.conditional and item.source not in accepted_sources
                        for item in compatible
                    ):
                        blocked = True
                    elif all(
                        item.conditional and ALTERNATIVE.search(item.text)
                        for item in compatible
                    ):
                        blocked |= not ALTERNATIVE.search(candidate.text)
                        # A new condition cannot inherit a quote for a different increase.
                        if all(
                            re.search(r"두\s*배|2\s*배", item.text)
                            for item in compatible
                        ):
                            blocked |= not re.search(r"두\s*배|2\s*배", candidate.text)
                    elif ALTERNATIVE.search(candidate.text) and candidate.conditional:
                        blocked |= not any(
                            item.conditional and ALTERNATIVE.search(item.text)
                            for item in compatible
                        )
                    if FINAL_AMOUNT.search(candidate.text) and not re.search(
                        r"미확정|확정\s*전|아직\s*확정되지", candidate.text
                    ):
                        blocked |= bool(compatible) and all(
                            ESTIMATE.search(item.text) for item in compatible
                        )
                if kind == "date":
                    if value in replaced_dates and (
                        re.search(r"방문|다시\s*(?:오|올)", candidate.text)
                        or (field == "follow_up" and not topic)
                    ):
                        blocked = True
                    if topic == "contact" and (actor := follow_up_actor(candidate)):
                        source_actors = {
                            follow_up_actor(item)
                            for fact, item in matches
                            if fact[2] == "contact" and follow_up_actor(item)
                        }
                        blocked |= bool(source_actors) and actor not in source_actors
                    if not matches and (
                        FULL_DATE.search(candidate.text)
                        or DEADLINE.search(candidate.text)
                    ):
                        blocked = True
                    if (
                        topic
                        and matches
                        and all(fact[2] and fact[2] != topic for fact, _ in matches)
                    ):
                        blocked = True
                if kind == "months":
                    use, _, month_topic = purpose.partition(":")
                    related = {fact[3].partition(":")[2] for fact, _ in matches} - {""}
                    if month_topic and related and month_topic not in related:
                        blocked = True
                    if (
                        topic == "acceptance"
                        and not use
                        and matches
                        and not any(
                            fact[3].partition(":")[0] != "eligible"
                            and not item.conditional
                            for fact, item in matches
                        )
                    ):
                        blocked = True
            for event, status, historical, subject in outcome_claims(candidate):
                if attributed:
                    blocked |= not any(
                        item.reported
                        and any(
                            fact[:3] == (event, status, historical)
                            and (not subject or fact[3] == subject)
                            for fact in outcome_claims(item)
                        )
                        for item in source_statements
                    )
                    continue
                if candidate.conditional:
                    continue
                if status == "declined":
                    blocked |= (event, status, historical) not in source_choices
                    continue
                compatible = [
                    fact[1]
                    for fact, _ in source_outcomes
                    if fact[0] == event
                    and fact[2] == historical
                    and (not subject or fact[3] == subject)
                ]
                if status in {"done", "not_done", "cancelled"}:
                    # A later promise does not undo an earlier verified result.
                    completed_states = [
                        state for state in compatible if state != "pending"
                    ]
                    if not completed_states or completed_states[-1] != status:
                        blocked = True
                if (
                    status == "pending"
                    and event in {"rectification", "change", "debit"}
                    and re.search(r"예정|하기로", candidate.text)
                    and not re.search(r"확인|조회|점검", candidate.text)
                ):
                    blocked |= status not in compatible
            if blocked:
                warnings.add(
                    "금액·기한 또는 처리 상태를 원문에서 확인할 수 없어 해당 문구를 제외했습니다."
                )
            else:
                kept.append(candidate.text)
        record[field] = "\n".join(kept)
        if not kept:
            evidence[field] = []
    if "action" in record:
        for item in source_statements:
            due = re.search(
                r"이번(?:에)?\s*(?:납부하실|납부할)\s*(?:건|기간은|분은)\s*(\d{1,3})\s*개월",
                item.text,
            )
            if not due or item.reported or item.conditional:
                continue
            month = due[1]
            selected = any(
                re.search(
                    rf"(?<!\d){month}\s*개월(?:분)?[^.。\n]{{0,18}}"
                    r"(?:납부\s*(?:예정|하기로|할)|만\s*납부)",
                    clause,
                )
                for clause in record["action"].splitlines()
            )
            if not selected:
                line = f"이번에 {month}개월분 납부 예정"
                record["action"] = "\n".join(filter(None, (record["action"], line)))
                if item.source not in evidence["action"]:
                    evidence["action"].append(item.source)
    return sorted(warnings)
