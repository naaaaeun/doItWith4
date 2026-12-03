"""Conservative word refinement. Original speaker/time metadata is never replaced."""

import difflib
import re

TERM_RULES = [{"from": "농화민", "to": "농어민"}, {"from": "경영차", "to": "경영체"}]
FARM_CONTEXT = r"농사|경작|농어민|농업|농민|경영체"


def normalize_terms(text, context=""):
    changes = []
    if not re.search(FARM_CONTEXT, context + " " + text):
        return text, changes
    for rule in TERM_RULES:
        if rule["from"] in text:
            text = text.replace(rule["from"], rule["to"])
            changes.append(dict(rule))
    return text, changes


def critical_signature(text):
    digits = re.findall(r"\d+", text)
    units = re.findall(r"\d[\d, .]*\s*(?:만|천|백|원|년|월|일|개월|시|분)", text)
    negatives = re.findall(r"않|없|못|아니|(?<![가-힣])안(?=[ 가-힣])", text)
    return digits, [re.sub(r"\s+", "", u) for u in units], negatives


def refine_segments(segments, asr_text=""):
    result = [
        dict(s, original_text=s["text"], review_reasons=[], term_changes=[])
        for s in segments
    ]
    source = "\n".join(s["text"] for s in segments)
    offsets = []
    position = 0
    for s in segments:
        offsets.append((position, position + len(s["text"])))
        position += len(s["text"]) + 1
    if isinstance(asr_text, str) and asr_text.strip() and len(asr_text) <= 45000:
        matcher = difflib.SequenceMatcher(None, source, asr_text, autojunk=True)
        opcodes = matcher.get_opcodes()
        matched = [0] * len(result)
        edits = [[] for _ in result]
        for tag, a, b, c, d in opcodes:
            if tag == "equal":
                for i, (start, end) in enumerate(offsets):
                    matched[i] += max(0, min(b, end) - max(a, start))
                continue
            owner = next(
                (
                    i
                    for i, (start, end) in enumerate(offsets)
                    if start <= a and b <= end
                ),
                None,
            )
            if owner is None:
                for i, (start, end) in enumerate(offsets):
                    if max(a, start) < min(b, end):
                        result[i]["review_reasons"].append("전사 결과가 다른 구간")
                continue
            start, end = offsets[owner]
            if tag == "replace" and b - a <= 80 and d - c <= 80:
                edits[owner].append((a - start, b - start, asr_text[c:d]))
            else:
                result[owner]["review_reasons"].append("전사 결과가 다른 구간")
        for i, row in enumerate(result):
            original = row["text"]
            coverage = matched[i] / max(len(original), 1)
            if not edits[i]:
                continue
            if coverage < 0.60:
                row["review_reasons"].append("두 전사의 차이가 커 원문 유지")
                continue
            revised = original
            for a, b, replacement in reversed(edits[i]):
                revised = revised[:a] + replacement + revised[b:]
            if critical_signature(original) != critical_signature(revised):
                row["review_reasons"].append("숫자·단위·부정 표현 불일치 — 원음 확인")
                continue
            if revised.strip() and revised != original:
                row["text"] = revised
                row["asr_refined"] = True
    context = " ".join(row["text"] for row in result)
    for row in result:
        row["text"], row["term_changes"] = normalize_terms(row["text"], context)
        for phrase in ["보물지원", "나쁘게당", "[확인 불가]", "[겹침]"]:
            if phrase in row["text"]:
                row["review_reasons"].append("표현 확인: " + phrase)
        row["review_reasons"] = list(dict.fromkeys(row["review_reasons"]))
    return result


ROUTINE_ACTIONS = {
    "신분증요청",
    "신분증제시요청",
    "신분증확인요청",
    "신분증을요청함",
    "신분증제시를요청함",
    "신분증확인",
    "인사",
    "감사인사",
    "잠시대기안내",
    "대기요청",
    "자리안내",
    "착석안내",
    "서명요청",
    "연락처확인요청",
}
ROUTINE_UNCERTAINTIES = {"신분증확인여부", "신분증제시여부"}


def omit_routine(text, uncertainties=False):
    parts = re.split(r"(?<!\d),(?!\d)|[;\n]+", text)
    excluded = ROUTINE_UNCERTAINTIES if uncertainties else ROUTINE_ACTIONS
    kept = [
        p.strip()
        for p in parts
        if re.sub(r"\s+", "", p.strip().rstrip(".")) not in excluded and p.strip()
    ]
    return ", ".join(kept)
