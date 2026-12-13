"""Conservative word refinement. Original speaker/time metadata is never replaced."""

import difflib
import re
import unicodedata

from glossary import all_terms

TERM_RULES = [
    {"from": "농화민", "to": "농어민"},
    {"from": "경영차", "to": "경영체"},
    {"from": "경련체", "to": "경영체"},
    {"from": "경련차", "to": "경영체"},
]
FARM_CONTEXT = r"농사|경작|농어민|농업|농민|경영체|경련체\s*등록"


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


def refine_with_neighbors(rows):
    """Correct only bounded expressions corroborated by adjacent turns."""
    terms = {
        compact
        for term in all_terms()
        if re.fullmatch(r"[가-힣]{4,12}", compact := re.sub(r"\s+", "", term))
    }
    terms.update(("분할납부", "일시납부"))
    protected = re.compile(
        r"완료|미납|기한|미희망|미신청|미접수|취소|철회|거절|확정|불가"
    )
    original_rows = [row["text"] for row in rows]
    for index, row in enumerate(rows):
        original = row["text"]
        neighbors = " ".join(
            original_rows[max(0, index - 2) : index]
            + original_rows[index + 1 : index + 3]
        )
        nearby = re.sub(r"\s+", "", neighbors)
        revised = original
        change = None
        if "분할납부" in nearby or re.search(r"분할\s*납부", original):
            phrase = re.search(
                r"(분할\s*납부)(?:를|로)?\s*두\s*알\s*(?:먹고\s*)?하게\s*되면(?=\s*(?:어떻게|어떤가요))",
                original,
            )
            if phrase:
                replacement = phrase[1] + "하게 되면"
                revised = (
                    original[: phrase.start()] + replacement + original[phrase.end() :]
                )
                change = {"from": phrase[0], "to": replacement}
        score = row.get("confidence")
        if revised == original and isinstance(score, (int, float)) and score < 0.75:
            candidates = [
                term for term in terms if term in nearby and not protected.search(term)
            ]
            for match in re.finditer(r"(?<![가-힣])[가-힣]{4,14}(?![가-힣])", original):
                word = match[0]
                if any(word.startswith(term) for term in terms) or protected.search(
                    word
                ):
                    continue
                options = set()
                for term in candidates:
                    base, suffix = word[: len(term)], word[len(term) :]
                    if len(base) != len(term) or suffix not in (
                        "",
                        "은",
                        "는",
                        "이",
                        "가",
                        "을",
                        "를",
                        "에",
                        "도",
                        "으로",
                        "로",
                    ):
                        continue
                    if sum(a != b for a, b in zip(base, term)) != 1:
                        continue
                    a = unicodedata.normalize("NFD", base)
                    b = unicodedata.normalize("NFD", term)
                    if (
                        difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()
                        >= 0.87
                    ):
                        options.add(term + suffix)
                if len(options) == 1:
                    replacement = options.pop()
                    revised = (
                        original[: match.start()]
                        + replacement
                        + original[match.end() :]
                    )
                    change = {"from": word, "to": replacement}
                    break
        if change and critical_signature(revised) == critical_signature(original):
            row["term_changes"].append(change)
            row["text"] = revised
    return rows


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
