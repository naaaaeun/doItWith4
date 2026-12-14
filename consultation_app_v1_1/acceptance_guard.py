"""Keep reception outcomes tied to the same transaction in the dialogue."""

import re

from outcome_validation import HISTORICAL, INVALIDATED, Statement, statements

OPERATION = re.compile(
    r"(?P<catchup>추납|추후\s*납부)|(?P<oldage>노령\s*연금)|"
    r"(?P<survivor>유족\s*연금)|(?P<disability>장애\s*연금)|"
    r"(?P<account>자동\s*이체|계좌\s*변경)|(?P<deferral>납부\s*예외)|"
    r"(?P<voluntary_continued>임의\s*계속\s*가입)|(?P<voluntary>임의\s*가입)|"
    r"(?P<local>지역\s*가입)|(?P<repayment>반납금)|(?P<support>보험료\s*지원)"
)
TOPICS = {
    "catchup": "추납 접수 가능 여부 문의",
    "account": "자동이체 변경 문의",
}
ACCEPTANCE = re.compile(r"(?<!미)접수|미접수")
NOT_DONE = re.compile(
    r"미접수|접수.{0,9}(?:불가|미진행|안\s*(?:됨|됐|되|했|하)|하지\s*않|되지\s*않|없|못\s*(?:함|했))"
)
OPEN = re.compile(
    r"접수(?:\s*(?:는|를|가|는요))?\s*(?:가능|여부|확인|예정|계획|요청|문의|검토|시|후|전|하겠|할)|"
    r"(?:추후|서류\s*보완\s*후)\s*접수|접수.*[?？]"
)
DONE = re.compile(r"접수\s*(?:완료|됨|됐|되었|했습니다|하였|했다|함|만\s*진행)")
BARE = re.compile(r"접수[.。 ]*$")
SCOPED_SPLIT = re.compile(
    r"(?:고|지만|으며|으나|[,，;])\s+(?=" + OPERATION.pattern + r")"
)


def reception_statements(text):
    for turn in statements(text):
        previous = 0
        for split in SCOPED_SPLIT.finditer(turn.text):
            yield Statement(turn.text[previous : split.start()], turn.role, turn.source)
            previous = split.end()
        yield Statement(turn.text[previous:], turn.role, turn.source)


def acceptance_state(text, *, candidate=False):
    if not ACCEPTANCE.search(text) or HISTORICAL.search(text):
        return None
    if NOT_DONE.search(text):
        return "not_done"
    if OPEN.search(text):
        return "open"
    if DONE.search(text) or (candidate and BARE.search(text)):
        return "done"
    return None


def acceptance_evidence(sources):
    states = {}
    current = None
    mentioned = set()
    ambiguous = False
    for turn in reception_statements("\n".join(sources.values())):
        topics = {m.lastgroup for m in OPERATION.finditer(turn.text)}
        if topics:
            mentioned.update(topics)
            current = next(iter(topics)) if len(topics) == 1 else None
        if turn.role != "staff" or turn.reported or INVALIDATED.search(turn.text):
            continue
        state = acceptance_state(turn.text)
        if state in {"done", "not_done"} and not turn.conditional:
            if current:
                states[current] = (state, turn.source)
            elif not topics:
                states[None] = (state, turn.source)
            if len(topics) > 1:
                ambiguous = True
    if ambiguous:
        states.pop(None, None)
    return states, mentioned


def protect_acceptance(record, evidence, sources):
    states, mentioned = acceptance_evidence(sources)
    changed = False
    for field in ("request", "action", "category", "follow_up", "uncertainties"):
        original = record.get(field, "")
        kept = []
        removed = False
        for turn in reception_statements(original):
            topics = {m.lastgroup for m in OPERATION.finditer(turn.text)}
            if not topics and len(mentioned) == 1:
                topics = mentioned
            outcome = acceptance_state(turn.text, candidate=True)
            supported = (
                next((states[t] for t in topics if t in states), states.get(None))
                if len(topics) <= 1
                else None
            )
            if (
                outcome == "done"
                and supported
                and supported[0] == "not_done"
                and not turn.conditional
                and not turn.reported
            ):
                removed = True
                if field == "request":
                    kept.append(TOPICS.get(next(iter(topics), None), "접수 절차 문의"))
                if supported[1] not in evidence[field]:
                    evidence[field].append(supported[1])
            else:
                kept.append(turn.text)
        if removed:
            changed = True
            record[field] = "\n".join(dict.fromkeys(kept))
            if not kept:
                evidence[field] = []
    return (
        ["원문의 미접수 상태와 충돌하는 접수 문구를 수정했습니다."] if changed else []
    )
