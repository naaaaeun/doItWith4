"""Final verification gate for a consultation record (v1.7.0).

Runs once, after every earlier stage, on the items that will be shown as the
one-line record. It never writes new wording of its own:

1. Remove: an item is dropped when it claims a completed operation that no
   staff utterance completed, carries a number absent from the selected
   transcript, or uses content words that appear nowhere in it.
2. Restore: a staff statement that carries a value or a processing status and
   is not reflected anywhere is added back in a shortened form of its own words.
3. Merge: items that repeat the same values or the same statement are reduced
   to one.
4. Dates: a relative date ("다음 달 말일") is written as the calendar date it
   means, counted from the consultation day (Korea time).

Only the selected transcript rows are used, so excluded speakers stay out.
"""

from __future__ import annotations

import calendar
import re
from datetime import datetime, timedelta, timezone

from record_policy import normalize_amounts

STAFF = {"직원", "상담직원", "상담원", "상담사", "담당자", "상담자"}
CUSTOMER = {"고객", "민원인", "신청인", "방문자", "내방객"}

# ---------------------------------------------------------------- tokens

ENDINGS = sorted(
    (
        "으로부터 에서는 까지는 으로는 이라고 라고 에게 께서 으로 에서 까지 부터 이고 이며 이다 "
        "입니다 습니다 했다 한다 하였다 되었다 됐다 된다 됨 함 은 는 이 가 을 를 의 에 와 과 도 만 로 "
        "하기로 하기 하여 해서 해 하는 하면 할 했고 했음 했습니다 됩니다 합니다"
    ).split(),
    key=len,
    reverse=True,
)

# Words a record may use although the speakers did not say them: field
# names, status words and neutral record vocabulary. No case-specific facts.
RECORD_WORDS = set(
    """
    본인내방 대리내방 동반내방 전화상담 본인 대리 동반 내방 방문 전화 상담 재방문 재통화 재문의
    문의 요청 안내 예정 완료 진행 결정 처리 미처리 미완료 미접수 미신청 미납부 미희망 희망
    접수 신청 확인 필요 여부 가능 불가 없음 없이 해당 관련 내용 사항 사유 민원 민원인 진술
    불만 불편 후속 일정 기한 기준 예상 총액 금액 보험료 연금액 지급액 월액 합계 추가 적용 변경
    기존 계좌 당일 오늘 이번 다음 추후 이후 이전 회신 연락 문자 발송 결과 대기 보류 유지 선택
    의사 의향 고객 직원 담당 부서 서류 자료 준비 지참 제출 보완 대조 조회 출력 발급 수령 송부
    납부 입금 출금 미납 환급 충당 승인 심사 철회 취소 정정 증가 감소 인상 변동 상향 하향
    분할 일시납 추납 반납 반납금 가입 자격 급여 청구 수급 통지 고지 방식 경로 방법 절차 창구
    정확 현재 최대 최소 전체 일부 나머지 각각 별도 이상 이하 미만 초과 개월 개월분 회차
    재개 밝힘 표명 상태 예상액 내역 해당 대상 기간 종류 사항 건 분 명 횟수 일자 날짜 미정 수신 우편 우편물 이메일 전자고지
    미비 부족 누락 미도래 도래 만료 해지 상실 취득 경과 제외 포함 대체 반영 산정 조정 감액
    """.split()
)

GENERIC = {
    "안내",
    "예정",
    "진행",
    "결정",
    "요청",
    "관련",
    "상담",
    "내용",
    "여부",
    "처리",
    "완료",
    "당일",
    "오늘",
    "고객",
    "민원인",
    "진술",
    "정확",
    "현재",
    "사유",
    "확인",
    "필요",
}


NUMBER_UNIT = re.compile(
    r"\d[\d,.]*\s*(?:만\s*(?:\d[\d,]*\s*천\s*)?)?\s*"
    r"(?:원|개월분|개월|월분|회차|회|일|월|년|명|분)?"
    r"(?:으로|에서|부터|까지|이고|이며|이|은|는|을|를|의|과|와|로|에|만)?"
)


def stems(text):
    out = []
    text = NUMBER_UNIT.sub(" ", text)
    for word in re.findall(r"[가-힣]+", text):
        changed = True
        while changed and len(word) > 2:
            changed = False
            for end in ENDINGS:
                if word.endswith(end) and len(word) - len(end) >= 2:
                    word = word[: -len(end)]
                    changed = True
                    break
        if len(word) >= 2 and not (len(word) == 2 and word.endswith("의")):
            out.append(word)
    return out


def values(text):
    """Comparable value tokens: money, months, counts, dates, years, people."""
    text = normalize_amounts(text)
    found = set()
    for value in re.findall(r"(?<![\d,])([\d,]+)\s*원", text):
        found.add("원:" + value.replace(",", ""))
    for value in re.findall(r"(?<!\d)(\d+)\s*개월", text):
        found.add("개월:" + str(int(value)))
    for value in re.findall(r"(?<!\d)(\d+)\s*회(?!신|차|의)", text):
        found.add("회:" + str(int(value)))
    for month, day in re.findall(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일", text):
        found.add(f"날짜:{int(month)}-{int(day)}")
    for value in re.findall(r"(?<!\d)(\d{4})\s*년", text):
        found.add("년:" + value)
    for value in re.findall(r"(?<!\d)(\d{1,2})\s*월분", text):
        found.add("월분:" + str(int(value)))
    for when, day in re.findall(r"(이번|다음)\s*달\s*(\d{1,2}\s*일|말일)", text):
        found.add(f"상대일:{when}-{re.sub(r'\s+', '', day)}")
    return found


# ---------------------------------------------------------------- sources


def split_speaker(line):
    label, sep, speech = line.partition(":")
    if not sep:
        label, sep, speech = line.partition("：")
    label = label.strip()
    if sep and label in STAFF:
        return "staff", speech.strip()
    if sep and label in CUSTOMER:
        return "customer", speech.strip()
    if sep and re.fullmatch(r"(?:화자|참석자)\s*[\w가-힣]+", label):
        return "", speech.strip()
    return "", line.strip()


SENTENCE = re.compile(r"(?<=[.!?。])\s+|\n+")
# Clause boundaries inside a sentence. The connective stays with the left
# clause so its tense remains visible ("안 했고" -> "안 했").
CLAUSE = re.compile(
    r"(?:이고|이며)\s+|(?<=했|됐|었|았|되|하|시)고\s+|(?:테니까|는데|지만)\s+|(?<=책정되|계산되|산정되)면\s+|,\s*그중\s+|\s+그중\s+"
)


def clauses(speech):
    for sentence in SENTENCE.split(speech):
        sentence = sentence.strip()
        if not sentence:
            continue
        for part in CLAUSE.split(sentence):
            part = part.strip(" ,")
            if part:
                yield part, sentence


def speech_rows(sources):
    rows = []
    for key, line in sources.items():
        role, speech = split_speaker(line)
        previous = rows[-1] if rows else None
        # The recogniser can cut one sentence into two rows of the same voice.
        if (
            previous is not None
            and role
            and previous["role"] == role
            and not re.search(r"[.!?。？！]\s*$", previous["speech"])
        ):
            previous["speech"] += " " + speech
            previous["line"] += "\n" + line
            continue
        rows.append({"id": key, "role": role, "speech": speech, "line": line})
    return rows


# ---------------------------------------------------------------- checks

EVENT_STEMS = {
    "접수": r"접수",
    "발송": r"발송|보내|보냈|송부|문자\s*드렸",
    "변경": r"변경|바꿔|바꿨",
    "처리": r"처리",
    "확인": r"확인",
    "지급": r"지급",
    "입금": r"입금|납부",
    "출력": r"출력|뽑아",
    "발급": r"발급",
    "승인": r"승인",
    "정정": r"정정",
    "환급": r"환급",
    "충당": r"충당",
    "철회": r"철회|취소",
    "등록": r"등록",
}
# An item claims completion only with an explicit completion form.
CLAIM = re.compile(
    r"(" + "|".join(EVENT_STEMS) + r")\s*(?:이|가|을|를|는|은)?\s*"
    r"(?:완료(?:됨|함)?|됨|됐|되었|했|함(?![께\w])|하였|처리됨|확정)"
)
# A plain noun form of these operations also reads as done ("청구서 접수").
NOUN_CLAIM = re.compile(r"(접수|발송|발급|환급|철회)\s*[.。]?$")
NOT_A_CLAIM = re.compile(
    r"예정|하기로|기로|하겠|드릴|드리겠|필요|요청|문의|여부|가능|불가|미완료|미처리|미접수|"
    r"않|없|안\s*함|안\s*했|희망|의사|보류|대기|중$|심사\s*중|안내받|하라고|후\s*\S*\s*예정|까지\s*\S+\s*예정|"
    r"후\s+\S{0,6}$|불만\s*접수|민원인\s*진술|진술"
)
DONE_TAIL = re.compile(
    r"^(?:\s*(?:을|를|이|가|은|는|도|만|까지|해|하여|처리|진행))*\s*"
    r"(?:했|됐|되었|됩니다|합니다|하였|드렸|완료|해\s*드렸|해\s*드렸|받았|마쳤|진행됐|진행했)"
)
NEG_TAIL = re.compile(r"^\s*\S{0,4}\s*(?:않|안\s|못|없|어려|불가)")


def staff_completed(event, rows):
    pattern = EVENT_STEMS[event]
    for row in rows:
        if row["role"] != "staff":
            continue
        for clause, _ in clauses(row["speech"]):
            if re.search(r"안\s*했|않았|못\s*했|하지\s*않|되지\s*않|없었", clause):
                continue
            for match in re.finditer(pattern, clause):
                tail = clause[match.end() : match.end() + 14]
                if DONE_TAIL.search(tail) and not NEG_TAIL.search(tail):
                    return True
    return False


def completion_claims(text):
    parts = re.split(r"\s+및\s+|\s*,\s+", text)
    if len(parts) > 1:
        # "A 가능 안내 및 신청 접수": each joined part makes its own claim.
        return set().union(*(completion_claims(part) for part in parts))
    if NOT_A_CLAIM.search(text):
        return set()
    events = {m[1] for m in CLAIM.finditer(text)}
    noun = NOUN_CLAIM.search(text.strip())
    if noun:
        events.add(noun[1])
    return events


FUNCTION_WORDS = set(
    "통해 통한 위해 위한 대해 대한 따라 따른 관해 관한 인해 인한 함께 모두 다시 아직 이미 바로 먼저 각각 그대로 별도로 대신".split()
)
FUNCTION_PREFIX = (
    "않",
    "안",
    "하",
    "되",
    "했",
    "됐",
    "할",
    "될",
    "해",
    "돼",
    "받",
    "주",
    "드",
    "있",
    "없",
    "같",
    "보",
    "말",
    "알",
)


def unsupported_words(text, source_compact):
    missing = []
    for word in stems(text):
        if word[0] in "미재" and len(word) > 2:
            word = word[1:]
        if word.startswith(FUNCTION_PREFIX) or word in FUNCTION_WORDS:
            continue
        if re.fullmatch(r"수(?:는|가|를|도)?", word):
            continue
        if word in RECORD_WORDS or word in source_compact:
            continue
        if any(
            word.startswith(w) or w.startswith(word)
            for w in RECORD_WORDS
            if len(w) >= 2
        ):
            continue
        if word[:2] in source_compact:
            continue
        missing.append(word)
    return missing


LABEL_ONLY = re.compile(
    r"^[가-힣\s·]{0,12}(?:예상액|예상연금액|총액|합계|기준|기한|일정|예정일|금액|입금\s*기한|납부\s*기한)$"
)
HOLD = re.compile(
    r"^(?:신청·접수|발송|날짜|납부|금액|개월\s*수|처리|접수)\s*(?:상태\s*)?확인\s*필요$|"
    r"\[(?:금액|개월 수|날짜) 확인 필요\]"
)
CONDITIONAL = re.compile(
    r"(?:하|되|이|으|리|지|시)면(?:은)?\b|비교|견적|가정|경우|예시|때로|때는|배로"
)
INSTRUCTION = re.compile(r"주시면\s*되(?:세요|십니다|요)")
ACCEPTED = re.compile(
    r"그\s*조건대로|그대로\s*(?:신청|접수)|그\s*금액으로|그렇게\s*(?:해|할)"
)
STATUS_PHRASE = re.compile(
    r"없습니다|없었습니다|없어요|않았습니다|않았어요|안\s*했|안\s*나왔|그대로입니다|그대로예요|"
    r"기존\s*계좌|접수했|접수됐|접수합니다|출력했|발급했|변경\s*접수|심사\s*중|보류|미정|"
    r"확정\s*전|어려워요|어렵습니다|받지\s*않|진행했|드렸습니다"
)
CORRECTION = re.compile(
    r"잘못\s*(?:읽|말|안내)|아까\s*\S+\s*(?:이라고|라고)|정정해서|번복|틀렸"
)
LIST_MARK = re.compile(r"^(?:첫째|둘째|셋째|마지막으로)[,\s]+")
DISCOURSE = re.compile(
    r"^(?:네|예|알겠습니다|그럼|그러면|아|좋습니다|말씀하신\s*부분을\s*확인하겠습니다)[.,!\s]+"
)


def record_style(clause):
    text = DISCOURSE.sub("", clause.strip())
    text = LIST_MARK.sub("", text)
    text = re.sub(r"[.。!?]+$", "", text).strip()
    text = re.sub(r"^(?:한\s+)?대략\s+", "약 ", text)
    text = re.sub(r"(원)\s*돈\b", r"\1", text)
    text = re.sub(
        r"^((?:약\s*)?[\d,]+\s*(?:만\s*)?(?:[\d,]+\s*)?원)\s*(?:정도\s*)?(납부\s*금액|납부\s*액|금액)(?:은|이)?\s*나오(?:시|세요|십니다|고)?$",
        r"\2 \1",
        text,
    )
    rules = [
        (r"나오시$|나오세요$|나옵니다$", "나옴"),
        (r"(?:해\s*)?주시면\s*되세요$", " 요청"),
        (r"르시$", "름"),
        (r"되세요$", "됨"),
        (
            r"(?:해\s*)?드리겠습니다$|하겠습니다$|해\s*드릴게요$|할게요$|드릴게요$",
            " 예정",
        ),
        (r"드릴\s*예정입니다$|할\s*예정입니다$|예정입니다$", " 예정"),
        (r"했습니다$|했어요$|하였습니다$|했$", "함"),
        (r"됐습니다$|되었습니다$|됐어요$|됐$", "됨"),
        (r"합니다$", "함"),
        (r"됩니다$", "됨"),
        (r"없었습니다$|없습니다$|없어요$", " 없음"),
        (r"않았습니다$|않았어요$", "않음"),
        (r"어렵습니다$|어려워요$", " 어려움"),
        (r"(?:입니다|이에요|예요)$", ""),
        (r"갑니다$", "감"),
        (r"납니다$", "남"),
        (r"주세요$", " 요청"),
        (r"(?:\s*안\s*했)$", " 안 함"),
        (r"되$", "됨"),
        (r"하$", "함"),
    ]
    for pattern, repl in rules:
        new = re.sub(pattern, repl, text)
        if new != text:
            text = new
            break
    text = re.sub(r"\s+", " ", text).strip(" ,")
    return text[:70]


DATE_EVENTS = {
    "발송": r"발송|보내|송부",
    "이체": r"이체|입금|납부",
    "방문": r"방문|오시|올게|재방문",
    "연락": r"전화|연락|회신|문자",
    "제출": r"제출|가져|챙겨|지참|가지고|갖춰",
    "지급": r"지급",
    "출금": r"출금",
}


def date_event_ok(text, rows):
    """A date must keep the operation it was spoken with."""
    dates = {v for v in values(text) if v.startswith(("날짜", "상대일"))}
    item_events = {
        name for name, pattern in DATE_EVENTS.items() if re.search(pattern, text)
    }
    if not dates or not item_events:
        return True
    for date in dates:
        spoken = set()
        for row in rows:
            for clause, _ in clauses(row["speech"]):
                if date in values(clause):
                    spoken |= {
                        n for n, p in DATE_EVENTS.items() if re.search(p, clause)
                    }
        if spoken and not item_events & spoken:
            return False
    return True


COMPACT = [
    (r"현재\s*납부하고\s*계신\s*", "현재 "),
    (r"(?<=보험료)(?:가|는|은)\s+(?=[\d약])", " "),
    (r"(?<=금액)(?:을|를)\s+", " "),
    (r"\s*(?:으로|로)\s*안내됨[.。]?$", " 안내"),
    (r"\s*안내됨[.。]?$", " 안내"),
    (r"(?:으로|로)?\s*처리하기로\s*결정함[.。]?$", " 결정"),
    (r"하기로\s*결정함[.。]?$", " 결정"),
    (r"[.。]$", ""),
]
SPLIT_LONG = re.compile(r"(?:이므로|이어서|하여|하며)\s+")


def compact(text):
    for pattern, repl in COMPACT:
        text = re.sub(pattern, repl, text)
    return re.sub(r"\s+", " ", text).strip()


def expand_long(entries):
    out = []
    for index, entry in enumerate(entries):
        fields = entry.get("fields", [])
        text = entry["text"]
        if (
            index
            and fields not in (["category"], ["complaint_reason"])
            and len(text) > 40
            and SPLIT_LONG.search(text)
        ):
            for part in SPLIT_LONG.split(text):
                part = compact(part)
                if len(part) >= 4:
                    out.append({**entry, "text": part})
            continue
        out.append({**entry, "text": compact(text) if index else text})
    return out


KST = timezone(timedelta(hours=9))
WEEKDAYS = "월화수목금토일"


def _month_shift(day, months):
    index = day.year * 12 + day.month - 1 + months
    return index // 12, index % 12 + 1


def _month_end(year, month):
    return calendar.monthrange(year, month)[1]


def absolute_dates(text, today):
    """Write relative dates as calendar dates counted from the consultation day."""

    def month(match):
        shift = {"이번": 0, "다음": 1, "다다음": 2}[match[1]]
        year, number = _month_shift(today, shift)
        day = match[2]
        if day == "말일" or day == "말":
            return f"{year}년 {number}월 말일"
        day_number = int(re.sub(r"\D", "", day))
        if not 1 <= day_number <= _month_end(year, number):
            return match[0]
        return f"{year}년 {number}월 {day_number}일"

    def week(match):
        shift = {"이번": 0, "다음": 1, "다다음": 2}[match[1]]
        monday = today - timedelta(days=today.weekday()) + timedelta(weeks=shift)
        target = monday + timedelta(days=WEEKDAYS.index(match[2]))
        return f"{target.year}년 {target.month}월 {target.day}일({match[2]})"

    def near(match):
        target = today + timedelta(days={"내일": 1, "모레": 2}[match[1]])
        return f"{target.year}년 {target.month}월 {target.day}일"

    text = re.sub(
        r"(다다음|이번|다음)\s*달\s*(말일|말(?!씀)|\d{1,2}\s*일)", month, text
    )
    text = re.sub(r"(다다음|이번|다음)\s*주\s*([월화수목금토일])요일", week, text)
    text = re.sub(r"(?<![가-힣])(내일|모레)(?![가-힣])", near, text)
    text = re.sub(r"(일)\s*(?:내로만|내로|이내로|안으로|안에|까지만)", r"\1까지", text)
    return re.sub(r"이체\s*처리\s*요청", "이체 요청", text)


def polarity(text):
    if re.search(
        r"미(?:접수|신청|납부|처리|완료)|않|없|안\s*함|안\s*했|불가|어려", text
    ):
        return "neg"
    if re.search(r"예정|하기로|하겠|드릴|까지", text):
        return "plan"
    return "other"


# ---------------------------------------------------------------- gate


def gate_entries(entries, sources, evidence=None, *, is_complaint=False, today=None):
    """Return (entries, warnings). ``entries`` are {"text", "fields"} dicts in
    display order. ``evidence`` (field -> quotes) receives quotes for restored
    items so that the evidence panel can show them."""
    rows = speech_rows(sources)
    all_speech = " ".join(row["speech"] for row in rows)
    source_compact = re.sub(r"\s+", "", all_speech)
    source_values = values(all_speech)
    customer_compact = (
        re.sub(
            r"\s+", "", " ".join(r["speech"] for r in rows if r["role"] == "customer")
        )
        or source_compact
    )
    warnings = []
    kept = []
    removed = {"claim": 0, "value": 0, "word": 0, "label": 0}

    entries = expand_long(entries)
    for index, entry in enumerate(entries):
        text = entry["text"].strip()
        fields = entry.get("fields", [])
        if index == 0 and "visit_status" in fields:
            kept.append(entry)
            continue
        if "category" in fields and fields == ["category"]:
            if len(re.sub(r"[^가-힣]", "", text)) >= 3:
                kept.append(entry)
            continue
        if HOLD.search(text):
            entry["hold"] = True
            kept.append(entry)
            continue
        if not values(text) and LABEL_ONLY.match(text):
            removed["label"] += 1
            continue
        if values(text) - source_values:
            removed["value"] += 1
            continue
        if re.match(r"^\s*(?:약\s*)?[\d,]+\s*원에서", normalize_amounts(text)):
            # A change of amount without its subject: use the staff clause.
            own = values(text)
            for row in rows:
                if row["role"] != "staff":
                    continue
                source_clause = next(
                    (c for c, _ in clauses(row["speech"]) if own <= values(c)), None
                )
                if source_clause:
                    entry = {**entry, "text": record_style(source_clause)}
                    text = entry["text"]
                    break
        statement = (
            text.startswith("불만 사유") or "진술" in text or "request" in fields
        )
        parts = re.split(r"\s+및\s+", text)
        if not statement and len(parts) > 1:
            sound = [
                part
                for part in parts
                if all(
                    staff_completed(event, rows) for event in completion_claims(part)
                )
            ]
            if sound and len(sound) < len(parts):
                removed["claim"] += 1
                text = " 및 ".join(sound)
                entry = {**entry, "text": text}
        claims = set() if statement else completion_claims(text)
        if any(not staff_completed(event, rows) for event in claims):
            removed["claim"] += 1
            continue
        if not date_event_ok(text, rows):
            removed["claim"] += 1
            continue
        if text.startswith("불만 사유"):
            body = re.sub(
                r"^불만\s*사유\s*[:：]\s*(?:민원인\s*진술\s*[—-]\s*)?", "", text
            )
            if unsupported_words(body, customer_compact):
                removed["word"] += 1
                continue
        elif unsupported_words(text, source_compact):
            removed["word"] += 1
            continue
        kept.append(entry)

    # ------------------------------------------------ restore missing facts
    def line_text():
        return " / ".join(e["text"] for e in kept if not e.get("hold"))

    accepted_offer = any(
        row["role"] == "customer" and ACCEPTED.search(row["speech"]) for row in rows
    )
    restored = 0
    insert_at = next(
        (
            i
            for i, e in enumerate(kept)
            if set(e.get("fields", []))
            & {"category", "follow_up", "uncertainties", "complaint_reason"}
        ),
        len(kept),
    )
    for row in rows:
        if row["role"] != "staff":
            continue
        for clause, sentence in clauses(row["speech"]):
            if clause.rstrip().endswith("?") or CORRECTION.search(sentence):
                continue
            if re.search(
                r"(?:가능하세요|하시겠어요|할까요|인가요|나요|세요)\??$",
                clause.strip(" ."),
            ) and not INSTRUCTION.search(clause):
                continue
            clause_values = values(clause)
            listed = bool(LIST_MARK.match(clause))
            status = bool(STATUS_PHRASE.search(clause))
            if not (clause_values or listed or status):
                continue
            current = line_text()
            current_values = values(current)
            conditional = bool(CONDITIONAL.search(clause)) and not INSTRUCTION.search(
                clause
            )
            if clause_values:
                missing = clause_values - current_values
                if not missing:
                    continue
                if conditional and not accepted_offer:
                    continue
                # A bare value ("24개월") joins the item that already carries
                # a value stated with it in the same sentence.
                bare = len(stems(re.sub(r"[\d,\s]+(?:개월|원|회|만)", "", clause))) == 0
                if bare or conditional:
                    surface = re.search(r"[\d,]+\s*(?:개월|원|회)", clause)
                    host = None
                    if surface:
                        # Prefer the item holding the value spoken right after it.
                        after = sentence[sentence.find(surface[0]) + len(surface[0]) :]
                        for candidate in re.finditer(
                            r"(?:\d[\d,]*\s*만\s*)?\d[\d,]*\s*(?:원|개월|회)", after
                        ):
                            wanted = values(candidate[0])
                            host = next(
                                (
                                    e
                                    for e in kept
                                    if wanted
                                    and wanted <= values(e["text"])
                                    and e.get("fields") != ["category"]
                                ),
                                None,
                            )
                            if host is not None:
                                break
                    if host is not None and surface and surface[0] not in host["text"]:
                        host["text"] = f"{surface[0].strip()}, {host['text']}"
                        restored += 1
                    continue
            else:
                words = [w for w in _content(clause)]
                compact = re.sub(r"\s+", "", current)
                if words:
                    hit = sum(1 for w in words if w in compact or w[:2] in compact)
                    if hit / len(words) >= 0.6 and (
                        polarity(clause) != "neg"
                        or any(
                            polarity(e["text"]) == "neg"
                            and set(stems(e["text"])) & set(words)
                            for e in kept
                        )
                    ):
                        continue
                if conditional:
                    continue
            text = record_style(clause)
            if len(text) < 4:
                continue
            kept.insert(
                insert_at, {"text": text, "fields": ["action"], "restored": True}
            )
            insert_at += 1
            restored += 1
            if evidence is not None and row["line"] not in evidence.setdefault(
                "action", []
            ):
                evidence["action"].append(row["line"])

    # ------------------------------------------------ release resolved holds
    if any(e.get("hold") for e in kept):
        kept = [
            e
            for e in kept
            if not e.get("hold") or not hold_resolved(e["text"], kept, rows)
        ]

    # ------------------------------------------------ merge repeats
    merged = 0
    result = []
    for entry in kept:
        result.append(entry)
    changed = True
    while changed:
        changed = False
        for a in list(result):
            if _protected(a, result):
                continue
            for b in result:
                if a is b or _protected(b, result):
                    continue
                if a.get("restored") is None and b.get("restored"):
                    continue
                if _redundant(a, b):
                    _absorb(b, a)
                    result.remove(a)
                    merged += 1
                    changed = True
                    break
            if changed:
                break

    today = today or datetime.now(KST).date()
    for entry in result:
        if entry.get("fields") != ["category"]:
            entry["text"] = absolute_dates(entry["text"], today)

    if removed["claim"]:
        warnings.append(
            "원문에서 완료되지 않은 처리를 완료로 적은 문구를 제외했습니다."
        )
    if removed["value"] or removed["word"]:
        warnings.append("원문에 없는 수치나 표현이 들어간 문구를 제외했습니다.")
    if restored:
        warnings.append(
            "직원 발언에서 빠진 수치·처리 상태를 원문 표현으로 보완했습니다. 확인해 주세요."
        )
    return result, warnings


def _protected(entry, result):
    fields = entry.get("fields", [])
    return (
        (result and entry is result[0] and "visit_status" in fields)
        or fields == ["category"]
        or entry["text"].startswith("불만 사유")
    )


def _absorb(keeper, dropped):
    for key in dropped.get("fields", []):
        if key not in keeper.setdefault("fields", []):
            keeper["fields"].append(key)


SYNONYM = {"선택": "결정", "희망": "요청"}


def _content(text):
    return {
        SYNONYM.get(w, w)
        for w in stems(text)
        if w not in GENERIC
        and w not in FUNCTION_WORDS
        and not w.startswith(FUNCTION_PREFIX)
    }


def _redundant(a, b):
    """True when ``a`` adds nothing that ``b`` does not already state."""
    if "request" in a.get("fields", []) and "request" not in b.get("fields", []):
        return False
    same_values = bool(values(a["text"])) and values(a["text"]) == values(b["text"])
    if same_values and a["text"] != b["text"]:
        # Same figure twice ("최대 119개월 가능" / "가능 개월 수는 119개월"):
        # keep the item that says more.
        noise = re.compile(r"^(?:개월|원|회|수(?:는|가|를)?)$")
        words = {
            e["text"]: {w for w in _content(e["text"]) if not noise.match(w)}
            for e in (a, b)
        }
        if bool(a.get("restored")) != bool(b.get("restored")):
            # A restored wording yields to the model's own item that covers it.
            restored, kept = (a, b) if a.get("restored") else (b, a)
            kept_compact = re.sub(r"\s+", "", kept["text"])
            if words[restored["text"]] and all(
                w in kept_compact or w[:2] in kept_compact
                for w in words[restored["text"]]
            ):
                return a is restored
        short, long_ = sorted(
            (a, b), key=lambda e: (len(words[e["text"]]), len(e["text"]))
        )
        long_compact = re.sub(r"\s+", "", long_["text"])
        qualifiers = [q for q in ("최대", "최소", "현재", "예상") if q in short["text"]]
        if (
            words[short["text"]]
            and all(q in long_["text"] for q in qualifiers)
            and all(
                w in long_compact or w[:2] in long_compact for w in words[short["text"]]
            )
        ):
            return a is short and not (a.get("fields") and "request" in a["fields"])
    for word in ("최대", "최소", "현재", "예상"):
        if word in a["text"] and word not in b["text"]:
            return False
    if polarity(a["text"]) == "neg" and polarity(b["text"]) != "neg":
        return False
    va, vb = values(a["text"]), values(b["text"])
    ca, cb = _content(a["text"]), _content(b["text"])
    compact_b = re.sub(r"\s+", "", b["text"])
    extra = {
        w for w in ca if w not in cb and w not in compact_b and w[:2] not in compact_b
    }
    if va and va == vb and ca and cb:
        overlap = len(ca & cb) / len(ca | cb)
        if overlap >= 0.5 and polarity(a["text"]) == polarity(b["text"]):
            if a.get("restored") and not b.get("restored"):
                return True
            if b.get("restored") and not a.get("restored"):
                return False
            return len(a["text"]) < len(b["text"]) or (
                len(a["text"]) == len(b["text"]) and a is not b
            )
    if va:
        if not va <= vb or extra:
            return False
        if a.get("restored") and not b.get("restored"):
            return True
        if va == vb and len(a["text"]) > len(b["text"]):
            return False
        return True
    if vb and not va:
        return not extra and bool(ca) and polarity(a["text"]) == polarity(b["text"])
    if polarity(a["text"]) != polarity(b["text"]):
        return False
    if (
        a.get("restored")
        and not b.get("restored")
        and ca
        and len(ca & cb) / len(ca) >= 0.6
    ):
        return True
    if not ca or extra:
        return False
    if ca == cb:
        if a.get("restored") and not b.get("restored"):
            return True
        if b.get("restored") and not a.get("restored"):
            return False
        return len(a["text"]) > len(b["text"])
    return True


def hold_resolved(text, kept, rows):
    """A generic hold is lifted when the staff utterances behind it are now
    reflected by verified items."""
    others = [e["text"] for e in kept if not e.get("hold")]
    joined = " / ".join(others)
    if re.search(r"신청·접수|접수", text):
        return bool(re.search(r"접수", joined)) and staff_completed("접수", rows)
    if "발송" in text:
        return bool(re.search(r"발송|문자", joined))
    if "날짜" in text:
        staff_values = set()
        for row in rows:
            if row["role"] == "staff":
                staff_values |= {
                    v for v in values(row["speech"]) if v.startswith("날짜")
                }
        return staff_values <= values(joined)
    if "납부" in text:
        return bool(re.search(r"납부", joined))
    return False
