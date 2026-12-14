"""Attach source evidence and hold consequential claims that validation rejected."""

import re

from outcome_validation import (
    VALUE_TOKEN,
    Statement,
    outcome_claims,
    statements,
    values,
)
from record_policy import normalize_amounts

REVIEW_FIELDS = ("request", "action", "category", "follow_up", "uncertainties")
PLACEHOLDER = re.compile(r"\[(금액|개월 수|날짜) 확인 필요\]")
TOPIC_WORDS = re.compile(
    r"추납|추후납부|납부예외|노령연금|유족연금|부양가족연금|월보험료|지원액|"
    r"가상계좌|자동이체|출금|지급|재방문|서류|접수|신청|발송|환급"
)
EVENT_LABELS = {
    "acceptance": "신청·접수 상태",
    "approval": "승인 상태",
    "change": "변경 상태",
    "delivery": "발송 상태",
    "debit": "출금 상태",
    "payment": "납부 상태",
    "pension_payment": "지급 상태",
    "rectification": "정정 상태",
    "rejection": "반려 상태",
}
VALUE_LABELS = {"money": "금액", "months": "개월 수", "date": "날짜"}


def compact(text):
    return re.sub(r"[\s,.。]+", "", normalize_amounts(text))


def relevant_quotes(text, quotes):
    normalized = compact(text)
    exact = [
        quote
        for quote in quotes
        if len(normalized) >= 5
        and normalized in compact(quote.partition(":")[2] or quote)
    ]
    if exact:
        return exact, "직접 일치 발언"
    topics = set(TOPIC_WORDS.findall(normalized))
    target_numbers = {
        (kind, value) for item in statements(text) for kind, value, _, _ in values(item)
    }
    matching = []
    for quote in quotes:
        quote_topics = topics & set(TOPIC_WORDS.findall(compact(quote)))
        quote_numbers = {
            (kind, value)
            for item in statements(quote)
            for kind, value, _, _ in values(item)
        }
        if (target_numbers & quote_numbers and (not topics or quote_topics)) or (
            not target_numbers and quote_topics
        ):
            matching.append(quote)
    return (matching, "관련 발언") if matching else ([], "연결된 근거 발언 없음")


def signatures(text):
    for clause in statements(text):
        for kind, value, topic, purpose in values(clause):
            yield (kind, value, topic, purpose), VALUE_LABELS[kind]
        for event, status, historical, subject in outcome_claims(clause):
            if event in EVENT_LABELS and status in {
                "done",
                "not_done",
                "cancelled",
                "pending",
            }:
                yield (event, status, historical, subject), EVENT_LABELS[event]


def hold_unverified_values(record, sources, review_items):
    known = {
        (kind, value)
        for quote in sources.values()
        for clause in statements(quote)
        for kind, value, _, _ in values(clause)
    }
    for field in (*REVIEW_FIELDS, "complaint_reason"):
        if not record.get(field):
            continue
        updated = []
        for clause in statements(record[field]):
            original = clause.text

            def verify(match):
                kind = match.lastgroup
                token = match[0]
                # Bare day counts can describe processing duration; the
                # outcome/date checks handle these only when they are dates.
                if kind == "date" and re.fullmatch(r"\d+\s*일", token):
                    return token
                if any((k, v) in known for k, v, _, _ in values(Statement(token))):
                    return token
                label = VALUE_LABELS[kind] + " 확인 필요"
                refs = relevant_quotes(original, sources.values())[0]
                review_items.append(
                    {
                        "text": label,
                        "original": original,
                        "reason": "원문에서 같은 수치나 날짜를 찾지 못했습니다.",
                        "evidence": refs,
                    }
                )
                return "[" + label + "]"

            updated.append(VALUE_TOKEN.sub(verify, original))
        if any(PLACEHOLDER.search(item) for item in updated):
            record[field] = "\n".join(updated)


def collect_holds(before, record, evidence, before_evidence, review_items):
    # Checking the facts which validators removed also covers those validators
    # which block a claim without knowing a safe replacement sentence.
    still_present = {key for text in record.values() for key, _ in signatures(text)}
    surviving_values = {key[:2] for key in still_present if key[0] in VALUE_LABELS}
    surviving_dates = [key for key in still_present if key[0] == "date"]
    rewritten = {compact(issue.get("original", "")) for issue in review_items}
    for field in REVIEW_FIELDS:
        remaining = compact(record.get(field, ""))
        for clause in statements(before.get(field, "")):
            original = clause.text
            if compact(original) in remaining or compact(original) in rewritten:
                continue
            missing = {
                label
                for key, label in signatures(original)
                if key not in still_present
                and not (key[0] in VALUE_LABELS and key[:2] in surviving_values)
                and not (
                    key[0] == "date"
                    and any(
                        key[2] and k[2] == key[2] and k[3] == key[3]
                        for k in surviving_dates
                    )
                )
            }
            for label in sorted(missing):
                # Do not duplicate an explicit uncertainty produced by a validator.
                text = f"{label} 확인 필요"
                if any(
                    i["text"] == text and i.get("original") == original
                    for i in review_items
                ):
                    continue
                refs = relevant_quotes(original, before_evidence.get(field, []))[0]
                review_items.append(
                    {
                        "text": text,
                        "original": original,
                        "reason": "최종 원문 대조에서 값 또는 처리 상태를 확정할 수 없어 보류했습니다.",
                        "evidence": refs,
                    }
                )
        for match in PLACEHOLDER.finditer(record.get(field, "")):
            text = f"{match[1]} 확인 필요"
            if not any(i["text"] == text for i in review_items):
                review_items.append(
                    {
                        "text": text,
                        "original": before.get(field, ""),
                        "reason": "원문과 일치하는 수치를 확인하지 못했습니다.",
                        "evidence": relevant_quotes(
                            before.get(field, ""), evidence.get(field, [])
                        )[0],
                    }
                )
    labels = {item["text"] for item in review_items}
    if labels:
        existing = " ".join(record.values())
        pending = [label for label in sorted(labels) if label not in existing]
        retained = record["uncertainties"]
        if retained in {"확인 필요", "추가 확인사항 언급 없음"}:
            retained = ""
        record["uncertainties"] = "\n".join(filter(None, [retained, *pending]))
