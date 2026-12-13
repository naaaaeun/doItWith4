"""History formatting and explicit visit-label defaults."""

import re

MANUAL_VISIT = {
    "self": "본인내방",
    "proxy": "대리내방",
    "companion": "동반내방",
    "phone": "전화상담",
}
VISIT_RULES = [
    (
        "전화상담",
        r"전화\s*상담(?:입니다|으로\s*(?:진행|문의))|전화로\s*(?:문의드|상담드)",
    ),
    (
        "대리내방",
        r"대신\s*(?:왔|방문했|오셨)|대리로\s*(?:왔|방문|오셨)|본인(?:은|이)\s*(?:못|안)\s*(?:왔|오셨)",
    ),
    (
        "동반내방",
        r"(?:배우자|남편|아내|부인|부모님|어머니|아버지|자녀|딸|아들)(?:와|과|이랑|랑)?\s*(?:같이|함께)\s*(?:왔|방문|오셨)|부부가?\s*(?:같이|함께)\s*(?:왔|방문|오셨)",
    ),
]


def visit_label(value, evidence, transcript, mode="auto"):
    if mode in MANUAL_VISIT:
        return MANUAL_VISIT[mode], [], "manual"
    for line in transcript.splitlines():
        if re.search(
            r"본인\s*(?:및|과)\s*배우자(?:가|께서)?\s*(?:내방|동반\s*방문)",
            line,
        ):
            return "본인 및 배우자 내방", [line], "speech"
    for label, pattern in VISIT_RULES:
        line = next(
            (
                line.strip()
                for line in transcript.splitlines()
                if re.search(pattern, line)
            ),
            None,
        )
        if line:
            return label, [line], "speech"
    if value in {"대리내방", "동반내방", "전화상담"} and evidence:
        return value, evidence, "speech"
    # Workflow default, not a claim that identity was verified.
    return "본인내방", [], "default"


def concise_action(action):
    """Separate record clauses and retain the stated amount in a spoken calculation."""
    parts = []
    for clause in re.split(
        r"\n+|(?<!\d),\s+|(?<=\d),\s+(?!\d{3}(?!\d))|(?<!\d)\.\s+(?=[가-힣])", action
    ):
        clause = re.sub(
            r"^(?:납부\s*금액|추납\s*보험료)(?:은|는|이|가)?\s*"
            r"(?:\d+\s*만\s*)?[\d,]+\s*원\s*(?:곱하기|[×*])\s*\d+\s*개월"
            r"\s*(?:로|이어서|이면|해서|을\s*곱하면)?\s*"
            r"((?:약\s*)?(?:[\d,]+\s*만\s*)?[\d,]*\s*원)"
            r"(?:\s*(?:예상|안내|입니다|으로\s*안내))?[.。\s]*$",
            r"예상 납부액 \1 안내",
            clause.strip(),
        )
        if clause:
            parts.append(clause)
    return "\n".join(parts)


def retain_explicit_details(record, evidence, sources):
    """Keep directly stated decisions and notices missed by the draft."""
    statements = [
        (re.sub(r"^[^:：]{1,40}[:：]\s*", "", line), line) for line in sources.values()
    ]
    choices = {}
    for speech, line in statements:
        for match in re.finditer(
            r"(일시납|분할\s*납부)(?:으로|로)\s*(?:해\s*주세요|부탁드려요|할게요)",
            speech,
        ):
            choices[re.sub(r"\s+", "", match[1])] = line
    details = []
    if len(choices) == 1:
        choice, line = next(iter(choices.items()))
        details.append((choice + " 선택", (choice + "선택",), line))

    applications = {}
    for speech, line in statements:
        match = re.search(
            r"(\d{1,3}\s*개월|(?:\d+\s*만\s*)?[\d,]+\s*원)"
            r"(?:\s*기준)?(?:으로|로)\s*(?:추납\s*)?(?:신청|접수)"
            r"\s*(?:해\s*주세요|부탁드려요|할게요)",
            speech,
        )
        if match and ("추납" in speech or "추납" in record["request"]):
            value = match[1]
            applications[re.sub(r"[,\s]", "", value)] = (value, line)
    for values in (
        [item for key, item in applications.items() if key.endswith("개월")],
        [item for key, item in applications.items() if key.endswith("원")],
    ):
        if len(values) == 1:
            value, line = values[0]
            details.append(
                (f"{value} 기준 추납 신청 요청", (f"{value} 기준 추납 신청",), line)
            )

    for speech, line in statements:
        if re.search(r"가상\s*계좌(?:를)?\s*(?:보내\s*드릴|발송할)", speech):
            details.append(("가상계좌 발송 예정 안내", ("가상계좌",), line))
        deadline = re.search(
            r"((?:다음\s*달|익월|이번\s*달|당월|\d{1,2}\s*월)\s*말일)"
            r"\s*(?:내(?:로|에|로만)?|까지(?:만)?)\s*"
            r"(?:이체|납부)\s*(?:처리\s*)?(?:해\s*주|해\s*주세요|하시면|해야|부탁|바랍니다)",
            speech,
        )
        if deadline:
            due = deadline[1]
            details.append((f"{due}까지 납부 안내", (due,), line))
        estimate = re.search(
            r"예상\s*연금액(?:은|이)?\s*([\d,]+\s*만\s*원)에서\s*"
            r"([\d,]+\s*만\s*원)(?:으로|까지)\s*(?:오르|증가|인상)",
            speech,
        )
        if estimate:
            before, after = estimate.groups()
            text = f"예상연금액 {before}에서 {after}로 증가 안내"
            details.append((text, (before, after), line))
        first_payment = re.search(
            r"(\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일)(?:에|부터)?\s*"
            r"(?:첫\s*지급|처음\s*지급)\s*(?:예정|됩니다|받으)",
            speech,
        )
        if first_payment:
            date = first_payment[1]
            details.append((f"{date} 첫 지급 예정 안내", (date,), line))
        for pattern, notice, markers in (
            (
                r"(?:소득|근로|사업)[^.!?]{0,100}?(?:연금액|노령연금)[^.!?]{0,25}?(?:감액될\s*수|줄어들\s*수)",
                "소득 활동에 따른 노령연금액 감액제도 안내",
                ("소득", "감액"),
            ),
            (
                r"분할\s*연금\s*(?:제도)?(?:(?:을|를|에\s*대해(?:서)?(?:도)?|도)?\s*(?:안내드리|설명드리)|인데요)",
                "분할연금 제도 안내",
                ("분할연금",),
            ),
            (
                r"(?:급여의\s*중복\s*조정|중복\s*급여\s*조정)(?:을|를|에\s*대해(?:서)?(?:도)?|도)?\s*(?:안내드리|설명드리)",
                "중복급여 조정 안내",
                ("중복급여", "조정"),
            ),
            (
                r"매년\s*1월[^.!?]{0,30}?물가[^.!?]{0,20}?반영",
                "매년 1월 물가변동 반영 안내",
                ("물가", "반영"),
            ),
            (
                r"25\s*일(?:이|에)?\s*(?:주말|토요일|공휴일|휴일)[^.!?]{0,55}?(?:전\s*영업일|직전\s*영업일|전\s*평일)",
                "25일이 휴일이면 전 영업일 지급 안내",
                ("휴일", "영업일"),
            ),
        ):
            if re.search(pattern, speech):
                details.append((notice, markers, line))

    def comparison(value):
        value = re.sub(r"[,\s]+", "", value)
        value = value.replace("익월", "다음달").replace("당월", "이번달")
        return re.sub(
            r"([0-9]{1,8})만([0-9]{0,4})원",
            lambda match: f"{int(match[1]) * 10000 + int(match[2] or '0')}원",
            value,
        )

    action = record["action"]
    for text, markers, source in details:
        compact = comparison(" ".join(record.values()))
        compact = re.sub(r"기준(?:으로|으로서)(?=추납신청)", "기준", compact)
        compact = re.sub(
            r"(일시납|분할납부)(?:을|를|으로|로)?(?:신청(?:하기로)?|납부(?:하기로)?)?(?:최종)?(?:선택|결정)",
            r"\1선택",
            compact,
        )
        requested = re.fullmatch(r"(.+)기준추납신청", comparison(markers[0]))
        action_clauses = [
            comparison(part) for part in concise_action(action).splitlines()
        ]
        already_decided = requested and any(
            re.search(
                rf"{re.escape(requested[1])}(?:기준)?(?:으로|로)?(?:추납)?(?:신청|접수)(?:하기로|해달라|요청|결정)",
                clause,
            )
            for clause in action_clauses
        )
        payment_selected = text in {"일시납 선택", "분할납부 선택"} and any(
            re.fullmatch(
                rf"(?:고객이|민원인이)?{text.split()[0]}(?:으로|로)?(?:신청|납부)(?:함)?[.。]?",
                clause,
            )
            for clause in action_clauses
        )
        if (
            already_decided
            or payment_selected
            or all(comparison(marker) in compact for marker in markers)
        ):
            continue
        if not action or action == "확인 필요":
            action = text
        else:
            action = f"{action.rstrip('.。 ')}\n{text}"
        record["action"] = action
        if source not in evidence["action"]:
            evidence["action"].append(source)


MONEY = re.compile(
    r"(?<![\d,.])([\d,]+)\s*만\s*([\d,]{1,5})?\s*원|(?<![\d,.])([\d,]+)\s*원"
)
MONTHS = re.compile(r"(?<![\d,.])\d+\s*개월")


def normalize_amounts(text, *, preserve_approximate=False):
    def format_amount(match):
        if (
            preserve_approximate
            and match[1]
            and re.search(r"약\s*$", text[: match.start()])
        ):
            return match[0]
        if match[3]:
            amount = int(match[3].replace(",", ""))
        else:
            amount = int(match[1].replace(",", "")) * 10000
            amount += int((match[2] or "0").replace(",", ""))
        return f"{amount:,}원"

    return MONEY.sub(
        lambda match: (
            format_amount(match)
            if all(
                len(group) <= 24 and any(c.isdigit() for c in group)
                for group in match.groups()
                if group
            )
            else match[0]
        ),
        text,
    )


def review_record_numbers(record, transcript):
    source = normalize_amounts(transcript)
    flagged = False
    for key in ("action", "request", "follow_up"):
        value = normalize_amounts(record[key], preserve_approximate=True)
        for pattern in (MONEY, MONTHS):
            supported = {
                re.sub(r"\s+", "", match[0]) for match in pattern.finditer(source)
            }

            def verify(match):
                nonlocal flagged
                if re.sub(r"\s+", "", normalize_amounts(match[0])) in supported:
                    return match[0]
                flagged = True
                return "[금액 확인 필요]" if pattern is MONEY else "[개월 수 확인 필요]"

            value = pattern.sub(verify, value)
        record[key] = value
    return flagged


def history_line(record, is_complaint=False, hashtags=()):
    fields = (
        "visit_status",
        "request",
        "action",
        "category",
        "follow_up",
        "uncertainties",
    )
    prefixes = r"^(?:상담일시|방문구분|본인\s*내방\s*여부|민원\s*요지|상담\s*진행\s*내용|문의\s*유형|후속\s*일정|확인\s*필요\s*사항)\s*[:：]\s*"
    parts = []
    seen = set()

    def informative(value):
        value = re.sub(prefixes, "", str(value or "").strip())
        value = re.sub(r"[\r\n]+", " ", value).replace("/", "·").strip()
        compact = re.sub(r"[\s.。]+", "", value)
        if not compact or re.fullmatch(
            r"(?:구체적인|일부)?(?:상담요지|주요안내내용|문의유형|후속일정|추가일정|추가확인사항|확인사항|불만사유|내용|정보|사항)?(?:확인필요|언급없음|미언급|없음|미확인|불명|확인불가|해당없음|미정|알수없음)",
            compact,
        ):
            return ""
        return value

    for key in fields:
        raw = record.get(key, "") or ""
        for item in raw.splitlines() if key == "action" else [raw]:
            value = informative(item)
            if key == "visit_status" and not value:
                value = "본인내방"
            normalized = re.sub(r"[\s.。]+", "", normalize_amounts(value))
            if value and normalized not in seen:
                parts.append(value)
                seen.add(normalized)
    # Drop a standalone premium statement if the same premium is already
    # identified as the basis of the customer's actual application.
    application_amounts = {
        amount
        for item in parts
        for amount in re.findall(
            r"([\d,]+원)\s*기준(?:으로)?\s*추납\s*(?:신청|접수)(?:\s*(?:요청|결정|함))?",
            normalize_amounts(item),
        )
    }
    parts = [
        item
        for item in parts
        if not (
            (
                statement := re.fullmatch(
                    r"(?:현재\s*)?월\s*보험료(?:는|가)?\s*([\d,]+원)(?:임|입니다)?[.。]?",
                    normalize_amounts(item),
                )
            )
            and statement[1] in application_amounts
        )
    ]
    if is_complaint:
        reason = informative(
            re.sub(
                r"^불만\s*사유\s*[:：]\s*", "", str(record.get("complaint_reason", ""))
            )
        )
        if reason:
            parts.append("불만 사유: " + reason)
    line = " / ".join(parts)
    tags = " ".join(dict.fromkeys(hashtags))
    return line + ("\n\n" + tags if tags else "")
