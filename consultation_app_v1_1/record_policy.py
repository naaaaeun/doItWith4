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
    if value == "동반내방" and not any(
        re.search(r"같이|함께|동반|동행|모시고|두 분이", quote)
        and not re.search(r"오지 않|못 왔|혼자 왔|집에 있", quote)
        for quote in evidence
    ):
        return "본인내방", [], "default"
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

    for index, (speech, line) in enumerate(statements[:-1]):
        # Apply a proposed period only when the customer directly accepts those terms.
        offer = re.search(
            r"^\s*(\d{1,3}\s*개월)\s*,?\s*월\s*([\d,]+\s*원)\s*기준"
            r"(?:으로)?\s*일시납(?:하면|할\s*경우)\s*총\s*"
            r"((?:약\s*)?[\d,]+\s*(?:만\s*)?원)",
            speech,
        )
        acceptance, accepted_line = statements[index + 1]
        if offer and re.match(
            r"(?:네[,.]?\s*)?(?:그\s*(?:조건대로|대로)|말씀하신\s*조건대로)"
            r"\s*일시납(?:으로)?\s*(?:접수|신청)",
            acceptance,
        ):
            period, monthly, total = offer.groups()
            details.extend(
                [
                    (f"{period} 추납 신청 결정", (period, "추납 신청 결정"), line),
                    (f"월 보험료 {monthly} 기준", (monthly, "기준"), line),
                    (f"일시납 총액 {total} 안내", (total, "총액"), line),
                ]
            )
            if accepted_line not in evidence["action"]:
                evidence["action"].append(accepted_line)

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
            r"예상\s*연금액(?:은|이)?\s*((?:약\s*)?[\d,]+\s*(?:만\s*)?원)에서\s*"
            r"((?:약\s*)?[\d,]+\s*(?:만\s*)?원)(?:으로|까지)\s*(?:올라|오르|증가|인상)",
            speech,
        )
        if estimate:
            before, after = estimate.groups()
            text = f"예상연금액 {before}에서 {after}으로 증가 안내"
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
                r"(?:25\s*일(?:이|에)?\s*)?(?:주말|토요일|공휴일|휴일)[^.!?]{0,55}?(?:앞\s*영업일|전\s*영업일|직전\s*영업일|전\s*평일)",
                "지급일이 휴일이면 전 영업일 지급 안내",
                ("휴일", "영업일"),
            ),
        ):
            if re.search(pattern, speech):
                if notice == "지급일이 휴일이면 전 영업일 지급 안내" and re.search(
                    r"25\s*일", speech
                ):
                    notice = "25일이 휴일이면 전 영업일 지급 안내"
                details.append((notice, markers, line))

    for speech, line in statements:
        if re.search(r"잔액(?:을)?\s*유지", speech):
            details.append(("잔액 유지 안내", ("잔액", "유지"), line))
        if re.search(
            r"(?:추납|추후납부)(?:은|는|을|를)?\s*(?:안\s*하고|하지\s*않|원하지\s*않|미희망)",
            speech,
        ):
            details.append(("추납 미희망", ("추납", "미희망"), line))

    def comparison(value):
        value = re.sub(
            r"[,\s]+", "", normalize_amounts(value, preserve_approximate=True)
        )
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


AMOUNT_TAIL = r"(?:[1-9]\d?\s*천\s*(?:[1-9]\d?\s*백\s*)?|[1-9]\d?\s*백\s*|[\d,]{1,5})"
MONEY = re.compile(
    rf"(?<![\d,.])([\d,]+)\s*만\s*({AMOUNT_TAIL})?\s*원|(?<![\d,.])([\d,]+)\s*원"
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
            tail = re.sub(r"[,\s]+", "", match[2] or "0")
            if re.search(r"[천백]", tail):
                units = {"천": 1000, "백": 100}
                amount += sum(
                    int(number) * units[unit]
                    for number, unit in re.findall(r"(\d+)([천백])", tail)
                )
            else:
                amount += int(tail)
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


FULL_DATE = re.compile(
    r"(?<!\d)(\d{4})[./-](\d{1,2})[./-](\d{1,2})(?!\d)"
    r"|(?<!\d)(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일"
)
RELATIVE_DATE = re.compile(
    r"(?:(?:이번|다음)\s*달|\d{1,2}\s*월)\s*(?:\d{1,2}\s*일|말일)"
)
DEBIT_COMPLETION = re.compile(
    r"출금\s*(?:완료(?:됨|함|되었습니다)?|됐(?:음|습니다|어요)|되었(?:음|습니다|어요)|됨)"
)
DEBIT_NEGATION = re.compile(
    r"미출금|출금\s*(?:완료\s*되지\s*않|되지\s*않|안\s*(?:됨|됐)|못\s*함)"
)
EXISTING_ACCOUNT = re.compile(r"이번\s*회차(?:는|에)?\s*기존\s*계좌")


def review_record_grounding(record, evidence):
    """Reject unsupported calendar years and accomplished withdrawals."""

    def date_key(match):
        return tuple(int(value) for value in match.groups() if value is not None)

    warnings = set()
    for key in ("request", "action", "follow_up", "uncertainties"):
        quotes = evidence.get(key, [])
        supported_dates = {
            date_key(match) for source in quotes for match in FULL_DATE.finditer(source)
        }
        checked = []
        for clause in record[key].splitlines():
            if any(
                date_key(match) not in supported_dates
                for match in FULL_DATE.finditer(clause)
            ):
                warnings.add("근거 발언에 없는 연도가 포함된 날짜를 정리했습니다.")
                original_dates = {
                    match[0]
                    for source in quotes
                    for match in RELATIVE_DATE.finditer(FULL_DATE.sub("", source))
                }
                if len(original_dates) != 1:
                    continue
                original_date = next(iter(original_dates))
                raw_parts = tuple(int(n) for n in re.findall(r"\d+", original_date))
                unknown_dates = [
                    date_key(match)
                    for match in FULL_DATE.finditer(clause)
                    if date_key(match) not in supported_dates
                ]
                if not raw_parts or any(
                    date[-len(raw_parts) :] != raw_parts for date in unknown_dates
                ):
                    continue
                clause = FULL_DATE.sub(
                    lambda match: (
                        match[0]
                        if date_key(match) in supported_dates
                        else original_date
                    ),
                    clause,
                )
            if (
                DEBIT_COMPLETION.search(clause)
                and not DEBIT_NEGATION.search(clause)
                and not any(
                    DEBIT_COMPLETION.search(quote) and not DEBIT_NEGATION.search(quote)
                    for quote in quotes
                )
            ):
                warnings.add(
                    "원문에서 확인되지 않은 출금 완료를 초안에서 제외했습니다."
                )
                if EXISTING_ACCOUNT.search(clause) and any(
                    EXISTING_ACCOUNT.search(quote) for quote in quotes
                ):
                    checked.append("이번 회차 기존 계좌 적용 안내")
                continue
            checked.append(clause)
        record[key] = "\n".join(checked)
    return sorted(warnings)


def fix_outcome_claims(record, evidence, sources):
    """Keep comparisons, intended actions and reported problems in their own scope."""
    warnings = set()
    source_lines = list(sources.values())
    comparison_amounts, ordinary_amounts = set(), set()
    for source in source_lines:
        for part in re.split(r"(?<=[.!?。])\s+", normalize_amounts(source)):
            amounts = {match[0] for match in MONEY.finditer(part)}
            if re.search(r"비교\s*견적|두\s*배.*(?:가정|이면)|인상할\s*경우", part):
                comparison_amounts.update(amounts)
            else:
                ordinary_amounts.update(amounts)
    comparison_only = comparison_amounts - ordinary_amounts
    intended_months = {
        match[1]: source
        for source in source_lines
        if (
            match := re.search(
                r"이번(?:에)?\s*(?:납부하실|납부할)\s*(?:건|기간은|분은)\s*(\d{1,3})\s*개월",
                source,
            )
        )
    }
    for key in ("request", "action", "follow_up", "uncertainties"):
        kept = []
        for clause in record[key].splitlines():
            if (
                re.search(r"추납|예상\s*연금|보험료|총액", clause)
                and not re.search(r"비교|가정|경우|이면|한다면|했을\s*때", clause)
                and any(
                    m[0] in comparison_only
                    for m in MONEY.finditer(normalize_amounts(clause))
                )
            ):
                warnings.add("비교 견적에만 나온 금액을 확정 조건에서 제외했습니다.")
                continue
            pending = re.search(r"(\d{1,3})\s*개월(?:분)?\s*미납\s*처리", clause)
            if (
                pending
                and pending[1] in intended_months
                and re.search(r"결정|선택|하기로", clause)
            ):
                warnings.add("납부할 기간을 미납 결정으로 적은 표현을 바로잡았습니다.")
                kept.append(f"이번에 {pending[1]}개월분 납부 예정")
                source = intended_months[pending[1]]
                if source not in evidence[key]:
                    evidence[key].append(source)
                continue
            if (
                key == "action"
                and "complaint_reason" in record
                and re.search(
                    r"정정\s*처리\s*예정일|변경\s*요청이\s*접수됨|기존\s*계좌에서\s*출금\s*중",
                    clause,
                )
                and not any(clause.rstrip(". ") in source for source in source_lines)
            ):
                warnings.add("불만 진술에서 추정한 실제 처리 상태를 제외했습니다.")
                continue
            kept.append(clause)
        record[key] = "\n".join(kept)
    if "complaint_reason" in record:
        for source in source_lines:
            reason = re.search(
                r"불만(?:을)?\s*접수해\s*주세요[.。]\s*(.+?)(?:\s*때문에\s*불편합니다)[.。]?$",
                source,
            )
            if reason and re.search(
                r"들었|안내받|연락을\s*받|기한을\s*넘|금액이\s*달", reason[1]
            ):
                record["complaint_reason"] = "민원인 진술 — " + reason[1].strip()
                evidence["complaint_reason"] = [source]
                break
    return sorted(warnings)


OUTCOME_NOTICES = (
    (
        r"납부\s*방식은?[^.!?]{0,25}(?:다음에|추후)\s*정",
        "납부 방식 추후 결정",
        (r"납부\s*방식", r"미정|추후|다음"),
    ),
    (
        r"분할(?:\s*시|할\s*때|납부하면)\s*이자가?\s*(?:붙|발생)",
        "분할납부 시 이자 발생 안내",
        (r"분할", r"이자"),
    ),
    (
        r"나머지(?:는)?[^.!?]{0,25}납부하지\s*않",
        "나머지 미납분은 이번에 납부하지 않기로 함",
        (r"나머지|만\s*납부", r"않|미납|만\s*납부"),
    ),
    (
        r"(?:오늘\s*)?정정\s*처리는?\s*(?:아직\s*)?안\s*했",
        "당일 정정 처리 없음",
        (r"정정", r"미처리|안\s*했|처리\s*없"),
    ),
    (
        r"오늘\s*처리된\s*신청은\s*없",
        "당일 신청 처리 없음",
        (r"접수|신청", r"미접수|않|(?:처리|접수)\s*없|없었|없다|없습"),
    ),
    (
        r"신청서\s*제출이나\s*접수는\s*없",
        "신청서 제출·접수 없음",
        (r"접수|신청", r"미접수|않|없었|없다|없습"),
    ),
    (
        r"오늘은?\s*신청(?:\s*접수)?(?:는|은)\s*없",
        "당일 신청 없음",
        (r"신청", r"미신청|않|없었|없다|없습"),
    ),
    (
        r"(?:두\s*배|인상)(?:로)?\s*올리지\s*않",
        "보험료 인상 미선택",
        (r"인상|두\s*배", r"않|미선택|미희망"),
    ),
)


def recover_outcome_details(record, evidence, sources):
    """Recover explicit statuses and follow-up duties without inferring decisions."""
    recovered = []

    def add(text, markers, source):
        existing = (
            " ".join(record.values()) + " " + " ".join(item[0] for item in recovered)
        )
        if not all(re.search(marker, existing) for marker in markers):
            recovered.append((text, source))

    for source in sources.values():
        speech = re.sub(r"^[^:：]{1,40}[:：]\s*", "", source)
        for pattern, text, markers in OUTCOME_NOTICES:
            if re.search(pattern, speech):
                add(text, markers, source)
        if re.search(r"신청\s*접수나\s*납부는\s*없", speech):
            add("당일 신청 접수·납부 없음", (r"접수", r"납부", r"없|미접수"), source)
        if match := re.search(
            r"첫\s*납부\s*기한(?:은|이)?\s*(" + RELATIVE_DATE.pattern + r")",
            speech,
        ):
            due = match[1]
            add(f"첫 납부 기한 {due}", (r"첫\s*납부", re.escape(due)), source)
        if match := re.search(
            r"((?:혼인관계증명서(?:\s*상세)?|제적등본|가입내역 확인 자료|타 기관 확인서|위임장|대리 확인 서류))"
            r"(?:가|의)?\s*(?:확인이\s*필요|가?\s*없어서|가?\s*필요)",
            speech,
        ):
            document = match[1]
            add(f"{document} 준비 안내", (re.escape(document),), source)
        if match := re.search(
            r"(휴직|폐업|퇴사|소득\s*중단)\s*이후[^.!?]{0,65}납부\s*예외\s*(?:를\s*)?문의",
            speech,
        ):
            add(
                f"{match[1]} 후 납부예외 문의",
                (re.escape(match[1]) + r"\s*(?:후|이후)",),
                source,
            )
        if match := re.search(
            r"(고지서|결정\s*통지서|납부내역\s*화면|접수\s*결과)(?:를|을)?\s*확인해야",
            speech,
        ):
            add(f"{match[1]} 확인 필요", (re.escape(match[1]),), source)
        if match := re.search(
            r"((?:\d{1,2}\s*월\s*\d{1,2}\s*일|다음\s*달\s*말일))에\s*"
            r"(직원이|민원인이)\s*([^.!?]{4,65}?)(?:하기로 했습니다)",
            speech,
        ):
            date, actor, task = match.groups()
            add(
                f"{date} {actor} {task} 예정",
                (re.escape(actor), re.escape(date), re.escape(task)),
                source,
            )
    for text, source in recovered:
        existing = record["action"]
        record["action"] = "\n".join(
            part
            for part in (
                existing
                if existing not in ("확인 필요", "주요 안내 내용 확인 필요")
                else "",
                text,
            )
            if part
        )
        if source not in evidence["action"]:
            evidence["action"].append(source)


def append_grounded_facts(record, evidence, facts, sources):
    """Keep independently extracted facts with verbatim supporting excerpts."""
    if not isinstance(facts, list):
        raise ValueError()
    for fact in facts[:30]:
        if not isinstance(fact, dict) or not isinstance(fact.get("source_id"), str):
            continue
        source = sources.get(fact["source_id"], "")
        text, quote = fact.get("text"), fact.get("quote")
        if not isinstance(text, str) or not isinstance(quote, str):
            continue
        text, quote = text.strip(), quote.strip()
        if not text or len(text) > 160 or len(quote) < 4 or quote not in source:
            continue

        def compact(value):
            return re.sub(r"[\s,.。]+", "", normalize_amounts(value))

        # Check critical values against this excerpt rather than unrelated turns.
        if any(
            compact(match[0])
            not in {compact(item[0]) for item in pattern.finditer(quote)}
            for pattern in (MONEY, MONTHS)
            for match in pattern.finditer(text)
        ):
            continue
        # Validate with this fact's own evidence before merging into shared action evidence.
        candidate = {
            "request": "",
            "action": text,
            "follow_up": "",
            "uncertainties": "",
        }
        if review_record_grounding(candidate, {"action": [quote]}):
            continue
        if compact(text) in compact(" ".join(record.values())):
            continue
        if record["action"] in ("", "확인 필요", "주요 안내 내용 확인 필요"):
            record["action"] = text
        else:
            record["action"] += "\n" + text
        if source not in evidence["action"]:
            evidence["action"].append(source)


def history_line(record, is_complaint=False, hashtags=(), *, entries=None):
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
    seen = {}
    part_fields = {}

    def informative(value):
        value = re.sub(prefixes, "", str(value or "").strip())
        value = re.sub(r"[\r\n]+", " ", value).replace("/", "·").strip()
        compact = re.sub(r"[\s.。]+", "", value)
        if not compact or re.fullmatch(
            r"(?:구체적인|일부)?(?:상담요지|주요안내내용|문의유형|후속일정|추가일정|추가확인사항|확인사항|불만사유|내용|정보|사항)?(?:확인필요|언급없음|미언급|없음|미확인|불명|확인불가|해당없음|미정|알수없음)",
            compact,
        ):
            return ""
        # Remove copula endings without changing decision or completion status.
        value = re.sub(r"(원|개월|회|일|명)(?:입니다|이다|임)[.。]?$", r"\1", value)
        value = re.sub(
            r"(신청|신청서|청구서)(?:이|가)?\s*접수(?:함|됐(?:다|습니다)|되었(?:다|습니다)|됨)[.。]?$",
            r"\1 접수",
            value,
        )
        return value

    followup_payment = re.compile(
        r"^(?:입금\s*기한\s*[:：]\s*)?"
        + RELATIVE_DATE.pattern
        + r"\s*(?:까지)?\s*(?:(?:입금|납부)(?:\s*요청|\s*안내)?)?[.。]?$"
    )
    for key in fields:
        raw = record.get(key, "") or ""
        for item in raw.splitlines() if key in {"action", "uncertainties"} else [raw]:
            value = informative(item)
            if key == "visit_status" and not value:
                value = "본인내방"
            normalized = re.sub(r"[\s.。]+", "", normalize_amounts(value))
            if (
                key == "follow_up"
                and (due := RELATIVE_DATE.search(value))
                and followup_payment.fullmatch(value)
            ):
                date = re.sub(r"\s+", "", due[0])
                if any(
                    date in re.sub(r"\s+", "", prior)
                    and re.search(r"입금|납부|이체", prior)
                    for prior in parts
                ):
                    continue
            if not value:
                continue
            if normalized not in seen:
                parts.append(value)
                part_fields[value] = [key]
                seen[normalized] = value
            elif key not in part_fields[seen[normalized]]:
                part_fields[seen[normalized]].append(key)
    # A specific, validated dependent entry makes the generic duplicate
    # redundant when both already carry the same application status.
    if any(re.search(r"1명\s*부양가족연금액\s*적용", item) for item in parts):
        parts = [
            item
            for item in parts
            if not re.fullmatch(r"부양가족연금액\s*적용\s*접수\s*안내", item)
            or not any(
                other != item and "부양가족연금액" in other and "접수" in other
                for other in parts
            )
        ]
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
            value = "불만 사유: " + reason
            parts.append(value)
            part_fields[value] = ["complaint_reason"]
    # A plain operation heading can be removed only when a completed
    # item has the same full subject, with no extra qualifier on the heading.
    completed = {}
    for value in parts:
        match = re.fullmatch(
            r"(.+?)(?:완료(?:됨|함)?|됐(?:다|습니다)|되었(?:다|습니다)|함|했습니다)[.。]?",
            value,
        )
        if match and re.search(r"(?:접수|발송|출금|납부|처리|변경|제출)\s*$", match[1]):
            completed[re.sub(r"\s+", "", match[1])] = value
    for value in list(parts):
        replacement = completed.get(re.sub(r"[\s.。]+", "", value))
        if replacement and replacement != value:
            part_fields[replacement].extend(
                key for key in part_fields[value] if key not in part_fields[replacement]
            )
            parts.remove(value)
    if entries is not None:
        entries.extend({"text": value, "fields": part_fields[value]} for value in parts)
    line = " / ".join(parts)
    tags = " ".join(dict.fromkeys(hashtags))
    return line + ("\n\n" + tags if tags else "")
