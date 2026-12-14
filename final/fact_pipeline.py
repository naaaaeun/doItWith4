"""Collect attributed claims before applying the record-wide checks."""

import re

from explicit_facts import recover_explicit_facts
from outcome_validation import statements, protect_critical_outcomes, values, Statement
from record_policy import (
    append_grounded_facts,
    concise_action,
    fix_outcome_claims,
    recover_outcome_details,
    retain_explicit_details,
)

FACT_TYPES = {
    "안내": None,
    "요청": r"신청|부탁|주세요|주십시오|싶|원하|할게|요청|하려",
    "완료": r"완료|해 드렸|접수됐|했습니다|됐|접수합니다|처리했|되었|했어요",
    "예정": r"예정|계획|드릴|겠습니다|할게|하기로|됩니다",
    "거절": r"빼|제외|아니|않|안\s*할|싫|미희망|거절|그대로",
    "비교": r"비교|경우|다면|하면|시면|가정|기준|때",
    "진술": None,
}
NEGATED = re.compile(r"아직|미완료|안\s*했|않|보류|취소|불가|예정|여부|[?？]")
COMPLETED = re.compile(r"(?:접수|납부|지급|처리|변경)\s*(?:완료|확정|됨|되었|했음)")
SUBJECTS = re.compile(r"배우자|대리인|자녀|부모|남편|아내")


def grounded_claims(facts, sources):
    for fact in facts[:30]:
        if not isinstance(fact, dict):
            continue
        kind = fact.get("kind")
        if kind is None:
            continue
        text, quote, ref = (fact.get(k) for k in ("text", "quote", "source_id"))
        if not all(isinstance(v, str) for v in (text, quote, ref, kind)):
            continue
        source = sources.get(ref, "")
        if kind not in FACT_TYPES or not quote or quote not in source:
            continue
        turns = [turn for turn in statements(source) if quote in turn.text]
        if not turns:
            continue
        turn = turns[0]
        marker = FACT_TYPES[kind]
        if marker and not re.search(marker, turn.text):
            continue
        if set(SUBJECTS.findall(text)) - set(SUBJECTS.findall(turn.text)):
            continue
        if kind == "완료" and (
            turn.role != "staff"
            or turn.reported
            or turn.conditional
            or NEGATED.search(turn.text)
        ):
            continue
        if kind != "완료" and COMPLETED.search(text):
            continue
        if turn.role == "customer" and kind == "안내":
            kind = "진술"
        if kind == "진술" and not turn.reported:
            continue
        # Bind calendar values to the cited clause, even when another turn
        # contains a plausible date for a different action.
        dates = {v for k, v, _, _ in values(Statement(quote)) if k == "date"}
        if any(
            k == "date" and v not in dates for k, v, _, _ in values(Statement(text))
        ):
            continue
        if kind == "비교" and not re.search("비교|가정", text):
            text = "비교 조건 — " + text
        if kind == "진술" and not text.startswith("민원인 진술"):
            text = "민원인 진술 — " + text
        yield {**fact, "text": text}


def collect_and_validate(record, evidence, facts, sources, omit_routine):
    claims = list(grounded_claims(facts, sources))
    warnings = []
    if len(claims) < len(facts):
        warnings.append("근거와 상태가 일치하지 않는 세부 항목을 제외했습니다.")
    append_grounded_facts(record, evidence, claims, sources)
    action = "\n".join(
        item for line in record["action"].splitlines() if (item := omit_routine(line))
    )
    record["action"] = concise_action(action) or "주요 안내 내용 확인 필요"
    retain_explicit_details(record, evidence, sources)
    recover_outcome_details(record, evidence, sources)
    recover_explicit_facts(record, evidence, sources)
    warnings.extend(fix_outcome_claims(record, evidence, sources))
    warnings.extend(protect_critical_outcomes(record, evidence, sources))
    if check_decisions(record, customer_decisions(sources)):
        warnings.append("민원인의 거절 발언과 충돌하는 결정을 제외했습니다.")
    return warnings


# Evaluate alternatives independently, preserving a later explicit correction.
CHOICE = re.compile(r"일시납(?:부)?|분할납부|분납|추납|납부|신청")
DECLINE = re.compile(
    r"안(?:하|할|해|내(?:겠|요|고|려고|기로))|하지않|않겠|말고|대신|미희망|거절|원하지않|취소할|아니고|아니라|빼(?:고|주|줘|겠)|제외(?:해|하|할)|하지말|안받|안낼|싫어|싫습니다"
)
COMMIT = re.compile(
    r"할래|할랍니다|바꿀게|변경할|바꿔주|할게|하겠|해주|해주세요|부탁|하기로|신청할|원합|하겠습니다|할께"
)
ASSERTION = re.compile(r"신청|선택|결정|예정|요청|희망|하기로|접수|완료|진행")
ALIAS = {"일시납부": "일시납", "분납": "분할납부"}


def choices(clause):
    tokens = [ALIAS.get(word, word) for word in CHOICE.findall(clause)]
    specific = set(tokens) & {"일시납", "분할납부", "추납"}
    return specific or set(tokens)


def customer_decisions(sources):
    decisions = {}
    for turn in statements("\n".join(sources.values())):
        if turn.role == "staff":
            continue
        compact = re.sub(r"\s+", "", turn.text)
        if turn.role == "" and not re.search(
            r"싫어요|싫습니다|바꿀게|바꿔주|할게|않을게|겠어요|겠습니다|주세요|줘요|할래|안해요|안할래|할께",
            compact,
        ):
            continue
        if compact.endswith(("?", "？")) and not re.search(
            r"(빼|제외해)주실래요[?？]$", compact
        ):
            continue
        for clause in re.split(
            r"(?<=빼고)|(?<=제외하고)|(?<=말고)|(?<=안하고)|(?<=대신)|(?<=아니라)|(?<=아니고)|(?<=않고)|[,，](?!\d)",
            compact,
        ):
            declined = bool(DECLINE.search(clause))
            if not declined and not COMMIT.search(clause):
                continue
            topics = choices(clause)
            # A single final payment method supersedes an earlier conflicting choice.
            methods = {"일시납", "분할납부"}
            selected = topics & methods
            if (
                not declined
                and len(selected) == 1
                and not re.search("가능|경우|조건|하면|문의", clause)
            ):
                for prior in methods - selected:
                    if decisions.get(prior):
                        decisions[prior] = False
            for topic in topics:
                decisions[topic] = not declined
    return decisions


# An explanation of available options is distinct from a claimed selection.
INFORMATION = re.compile(
    r"(?:신청|선택|접수|납부)?(?:가능(?:여부)?|방법|절차|조건|비용|기한|한도|장단점|문의|비교)(?:안내|설명|요청|함)*[.。]?$"
)
NON_DECISION = re.compile(
    r"취소|보류|미신청|미접수|하지못|미결정|선택안함|신청안함|하지않|선택하지|신청의사없"
)
DEFINITE = re.compile(
    r"선택(?:함|결정|완료|안내)|신청(?:함|완료|결정|예정|요청)|접수완료|하기로|확정"
)


def conflicts(clause, decisions):
    compact = re.sub(r"\s+", "", clause)
    if not any(decisions.get(key) is False for key in choices(compact)):
        return False
    if DECLINE.search(compact) or NON_DECISION.search(compact):
        return False
    if DEFINITE.search(compact):
        return True
    return bool(ASSERTION.search(compact) and not INFORMATION.search(compact))


def check_decisions(record, decisions):
    removed = False
    for field in ("action", "request", "follow_up"):
        kept = []
        for line in record[field].splitlines():
            parts = re.split(
                r"[,，](?!\d)|;|(?<=[.。])\s+|(?<=선택)\s+및\s+(?=(?:분납|분할납부|일시납)\s*선택)",
                line,
            )
            valid = [part.strip() for part in parts if not conflicts(part, decisions)]
            if len(valid) == len(parts):
                kept.append(line)
            else:
                removed = True
                kept.extend(filter(None, valid))
        record[field] = "\n".join(kept)
    return removed
