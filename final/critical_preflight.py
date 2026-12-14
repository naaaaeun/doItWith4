"""Check consequential claims at the boundary before presenting the history."""

from collections import defaultdict
import re

from outcome_validation import (
    ACCEPTED_OFFER,
    ALTERNATIVE,
    AMENDED,
    AMOUNT_CHANGE,
    DATE_TOKEN,
    INVALIDATED,
    REPORTED_PREFIX,
    Statement,
    outcome_claims,
    staff_notice,
    statements,
    values,
)
from record_policy import MONEY, normalize_amounts
from explicit_facts import FAMILY, FAMILY_EXTRA, FAMILY_TOTAL

PRODUCTS = {
    "old_age": r"노령\s*연금",
    "survivor": r"유족\s*연금",
    "disability": r"장애\s*연금",
    "catch_up": r"추납|추후\s*납부",
    "deferral": r"납부\s*예외",
    "account": r"자동\s*이체|계좌\s*변경",
}
PRODUCT = re.compile("|".join(f"(?P<{key}>{value})" for key, value in PRODUCTS.items()))
APPLICATION = {"acceptance", "approval", "rejection", "pension_payment", "payment"}
FIRST = re.compile(r"첫\s*지급|최초\s*지급|지급\s*개시|처음\s*지급")
HOLIDAY_RULE = re.compile(r"(?:휴일|공휴일|주말).{0,22}(?:직전|전|앞)\s*영업일")
RECURRING = re.compile(r"매월|매달|월마다|정기\s*지급")
VISIT = re.compile(r"방문|내방|다시\s*(?:오|올)")
CANCELLED_VISIT = re.compile(
    r"(?:방문|일정|약속).{0,14}(?:취소|철회)|(?:못|안)\s*(?:갑니다|가요|갈|옵니다|와요|올)"
)
MATERIAL_COUNT = re.compile(r"(?<![\d,.])(\d{1,5})\s*(개월|회|명|년)(?![\d.])")
ELIGIBILITY = re.compile(
    r"(?:수급|지원|가입|감면|면제)\s*(?:자격|대상|요건)|(?:연금|지원금)\s*(?:수급권|지급\s*대상)"
)
DETERMINED = re.compile(
    r"확정|충족|인정됐|대상임|해당함|승인|결정됐|해당(?:됩니다|하세요)"
)
OPEN = re.compile(
    r"확인|조회|검토|심사|문의|가정|예정|미확정|가능|기준|취소|"
    r"않|없|아니|대상인지|여부|못|안\s*(?:됐|됨|되)"
)
IDENTITY = re.compile(r"본인\s*(?:확인|인증)|신분증\s*(?:확인|검증)")
VERIFIED = re.compile(r"완료|했습니다|했음|됐|되었|끝났|확인함|확인했")
DEBIT_DATE = re.compile(r"출금\s*(?:예정\s*)?일|출금(?:됩니다|될|\s*예정)|출금\s*날짜")
PAYMENT_CONFIRM_DEADLINE = re.compile(
    r"(?:납부|입금|이체)\s*(?:여부\s*)?확인\s*(?:기한|마감|시한)|까지\s*(?:납부|입금|이체)\s*(?:여부\s*)?(?:확인|조회|점검)"
)
PAYMENT_DUE = re.compile(r"(?:고지(?:의)?|납부|입금|이체)\s*(?:기한|마감|시한)")
DATE_CHECK = re.compile(r"확인|조회|문의|질문|점검|알아보")
ACCOUNT = re.compile(r"(?:새|신규|기존)\s*계좌|자동\s*이체")
ACCOUNT_APPLIED = re.compile(
    r"이미\s*적용|적용\s*완료|적용됐|적용됨|적용되었|적용했습니다|반영됐|반영됨"
)
DEPENDENT_AMOUNT = re.compile(r"부양\s*가족\s*연금(?:액)?|가산액|추가액")
PENSION_SUM = re.compile(
    r"합계|총\s*(?:월\s*연금액|지급액)|전체\s*(?:월\s*)?(?:연금액|지급액)"
)
BASE_PENSION = re.compile(
    r"기존\s*(?:월\s*)?(?:예상(?:연금)?액|연금액|지급액)|기본\s*(?:월\s*)?(?:연금액|지급액)"
)
DRAFT_PAIR = re.compile(r"(\d[\d,]*원)(?:에서|부터)\s*(\d[\d,]*원)")
RANGE = re.compile(r"(?:변동|변경|등락)\s*범위")
TRANSITION = re.compile(
    r"(?:에서|부터).{0,24}(?:으로|로).{0,12}(?:오르|오른|올라|상승|증가|하락|감소)"
)
REPORTED_CLAIM = re.compile(r"확정|완료|처리됨|됐|되었|했음|지급함|기한을\s*넘")


def products(item: Statement):
    return {match.lastgroup for match in PRODUCT.finditer(item.text)}


def date_uses(item: Statement, offset=None):
    if offset is not None:
        anchors = [
            (match.start(), match.end(), role)
            for pattern, role in (
                (FIRST, "first"),
                (RECURRING, "recurring"),
                (VISIT, "visit"),
            )
            for match in pattern.finditer(item.text)
        ]
        if len({role for _, _, role in anchors}) > 1:
            candidates = [anchor for anchor in anchors if anchor[0] <= offset]
            closest = max(candidates, default=None)
            if closest is not None:
                return {closest[2]}
    roles = set()
    if FIRST.search(item.text):
        roles.add("first")
    if RECURRING.search(item.text):
        roles.add("recurring")
    if VISIT.search(item.text):
        roles.add("visit")
    return roles


def counts(item: Statement):
    # Calendar years are validated as dates in the existing guard.
    numeric = {
        (int(match[1]), match[2])
        for match in MATERIAL_COUNT.finditer(item.text)
        if match[2] != "년" or int(match[1]) < 1900
    }
    korean = {"한": 1, "두": 2, "세": 3, "네": 4}
    numeric.update(
        (korean[match[1]], "명")
        for match in re.finditer(
            r"(?<![가-힣])([한두세네])\s*(?:분|명)(?=[의이은을과도에]|[^가-힣]|$)",
            item.text,
        )
    )
    return numeric


def money_precision(item):
    for match in MONEY.finditer(item.text):
        amount = re.sub(r"[\s,]+", "", normalize_amounts(match[0]))
        before = item.text[max(0, match.start() - 14) : match.start()]
        after = item.text[match.end() : match.end() + 10]
        approx = bool(
            re.search(r"(?:약|대략)\s*$", before)
            or re.match(r"\s*(?:정도|가량)", after)
        )
        yield amount, approx


def is_debit_date_assertion(item):
    return bool(
        DEBIT_DATE.search(item.text)
        and not DATE_CHECK.search(item.text)
        and not re.search(r"미정|미확정|아직|않|모르|불가", item.text)
        and not item.text.endswith("?")
    )


def canonical_money(text):
    value = normalize_amounts(text)
    if match := MONEY.search(value):
        return match[0].replace(",", "")
    return ""


def family_amount_roles(spoken):
    roles = defaultdict(set)
    for item in spoken:
        if (
            not staff_notice(item)
            or item.conditional
            or INVALIDATED.search(item.text)
            or not FAMILY.search(item.source)
        ):
            continue
        for role, pattern in (
            ("dependent", FAMILY_EXTRA),
            ("total", FAMILY_TOTAL),
        ):
            for match in pattern.finditer(item.text):
                if amount := canonical_money(match[1]):
                    if role != "total" or (
                        amount,
                        "dependent",
                    ) not in amount_roles_in_clause(item):
                        roles[amount].add(role)
        for token in BASE_PENSION.finditer(item.text):
            if match := MONEY.search(item.text, token.end()):
                if match.start() - token.end() <= 12:
                    roles[canonical_money(match[0])].add("base")
    return roles


def amount_roles_in_clause(item):
    # A total inherits its explicit owner. E.g. a dependent-benefit total
    # is still a dependent amount, whereas a separate "월 합계" is not.
    start = 0
    for match in MONEY.finditer(item.text):
        phrase = item.text[start : match.start()]
        dependent = DEPENDENT_AMOUNT.search(phrase)
        total = PENSION_SUM.search(phrase)
        base = BASE_PENSION.search(phrase)
        if dependent and (
            not total
            or not re.search(
                r"을?\s*포함(?:한|해|하여)\s*|을?\s*합(?:한|해|하여)", phrase
            )
        ):
            role = "dependent"
        elif total:
            role = "total"
        elif base:
            role = "base"
        else:
            role = None
        if role:
            yield canonical_money(match[0]), role
        start = match.end()


def is_eligibility_decision(item: Statement):
    return bool(
        ELIGIBILITY.search(item.text)
        and DETERMINED.search(item.text)
        and not OPEN.search(item.text)
        and not item.conditional
    )


def is_identity_completed(item: Statement):
    return bool(
        IDENTITY.search(item.text)
        and VERIFIED.search(item.text)
        and not re.search(r"필요|예정|않|없|아니|불가|요청|부탁", item.text)
        and not item.conditional
    )


def protect_final_history(record, evidence, sources):
    """Remove unsupported findings even if added by a recovery step."""
    spoken = list(statements("\n".join(sources.values())))
    accepted_offer_sources = {
        item.source
        for item, reply in zip(spoken, spoken[1:])
        if item.role == "staff"
        and reply.role == "customer"
        and ACCEPTED_OFFER.search(reply.text)
        and not ALTERNATIVE.search(item.text)
    }
    family_roles = family_amount_roles(spoken)
    decisions = decision_support(spoken, sources)
    supported = defaultdict(set)
    for turn in spoken:
        if not turn.text.endswith("?"):
            for label, value in labeled_values(turn.text):
                supported[label].add(value)
    companion = "동반" in record.get("visit_status", "") or "및 배우자" in record.get(
        "visit_status", ""
    )
    authoritative = [
        item for item in spoken if staff_notice(item) and not item.conditional
    ]
    supported_counts = set().union(*(counts(item) for item in spoken))
    date_scope = defaultdict(set)
    cancelled = set()
    reconfirmed = set()
    outcomes = defaultdict(set)
    reported_outcomes = defaultdict(set)
    eligibility = set()
    amount_precisions = defaultdict(set)
    generic_payment_due = {
        date: item.source
        for item in authoritative
        if PAYMENT_DUE.search(item.text)
        and not PAYMENT_CONFIRM_DEADLINE.search(item.text)
        for kind, date, _, _ in values(item)
        if kind == "date"
    }
    confirmed_payment_review = {
        date
        for item in authoritative
        if PAYMENT_CONFIRM_DEADLINE.search(item.text)
        for kind, date, _, _ in values(item)
        if kind == "date"
    }
    debit_dates = {
        date
        for item in authoritative
        if is_debit_date_assertion(item)
        for kind, date, _, _ in values(item)
        if kind == "date"
    }
    transitions = {}
    general_holiday_source = next(
        (
            item.source
            for item in spoken
            if staff_notice(item)
            and HOLIDAY_RULE.search(item.text)
            and not FIRST.search(item.text)
        ),
        "",
    )
    applied_account = any(
        ACCOUNT.search(item.text)
        and ACCOUNT_APPLIED.search(item.text)
        and not re.search(r"예정|않|안\s*(?:됐|됨)|없", item.text)
        for item in authoritative
    )
    identity_completed = any(is_identity_completed(item) for item in authoritative)
    for item in spoken:
        for amount, approximate in money_precision(item):
            amount_precisions[amount].add(approximate)
        if staff_notice(item) and TRANSITION.search(item.text) and "예상" in item.text:
            normalized = normalize_amounts(item.text)
            direction = "감소" if re.search(r"하락|감소", item.text) else "증가"
            for change in AMOUNT_CHANGE.finditer(normalized):
                transitions[change.groups()] = (
                    direction,
                    item.source,
                    not item.conditional or item.source in accepted_offer_sources,
                )
        dates = {value for kind, value, _, _ in values(item) if kind == "date"}
        for match in DATE_TOKEN.finditer(item.text):
            for kind, date, _, _ in values(Statement(match[0])):
                if kind == "date":
                    date_scope[date].update(date_uses(item, match.start()))
        if CANCELLED_VISIT.search(item.text):
            cancelled.update(dates)
        elif (
            staff_notice(item) and VISIT.search(item.text) and AMENDED.search(item.text)
        ):
            reconfirmed.update(dates)
        for event, status, _, _ in outcome_claims(item):
            if event in APPLICATION:
                if staff_notice(item) and not item.conditional:
                    outcomes[event, status].update(products(item))
                elif item.reported:
                    reported_outcomes[event, status].update(products(item))
        if staff_notice(item) and is_eligibility_decision(item):
            eligibility.update(products(item) or {""})

    # Confirmations only restore a cancelled date if they occur later.
    last_cancelled = set()
    if cancelled & reconfirmed:
        for item in spoken:
            dates = {value for kind, value, _, _ in values(item) if kind == "date"}
            if CANCELLED_VISIT.search(item.text):
                last_cancelled.update(dates)
            elif (
                staff_notice(item)
                and VISIT.search(item.text)
                and AMENDED.search(item.text)
            ):
                last_cancelled.difference_update(dates)
    cancelled = (cancelled - reconfirmed) | last_cancelled

    removed = False
    for field, draft in record.items():
        if field == "visit_status":
            continue
        kept = []
        for item in statements(draft):
            attributed = bool(REPORTED_PREFIX.match(item.text))
            claimed_products = products(item)
            reject = bool(counts(item) - supported_counts)
            if not companion and COMPANION.search(item.text):
                reject = True
            for label, value in labeled_values(item.text):
                group = (
                    ("premium", "share", "support")
                    if label in ("premium", "share", "support")
                    else ("payment", "document", "debit")
                )
                if value not in supported[label] and any(
                    value in supported[key] for key in group
                ):
                    reject = True
            for match in re.finditer(
                r"(일시납|분할납부|분납|추납)(?:으로|로)?(?:신청)?(?:선택|결정|하기로)",
                re.sub(r"\s+", "", item.text),
            ):
                topic = match[1] if match[1] != "분납" else "분할납부"
                if not decisions.get(topic) and not re.search(
                    r"취소|보류|미희망|가능|문의", item.text
                ):
                    reject = True
            for amount, role in amount_roles_in_clause(item):
                if family_roles and role not in family_roles.get(amount, set()):
                    reject = True
            if (
                ACCOUNT.search(item.text)
                and ACCOUNT_APPLIED.search(item.text)
                and not item.conditional
            ):
                if not re.search(r"예정|않|안\s*(?:됐|됨)|없|여부", item.text):
                    reject |= not applied_account
            for amount, approximate in money_precision(item):
                reject |= not approximate and amount_precisions[amount] == {True}

            if (
                general_holiday_source
                and FIRST.search(item.text)
                and HOLIDAY_RULE.search(item.text)
            ):
                if not any(
                    staff_notice(src)
                    and FIRST.search(src.text)
                    and HOLIDAY_RULE.search(src.text)
                    for src in spoken
                ):
                    reject = True
                    kept.append("지급일이 휴일이면 전 영업일 지급 안내")
                    if general_holiday_source not in evidence[field]:
                        evidence[field].append(general_holiday_source)
            if is_identity_completed(item):
                reject |= not identity_completed
            if is_eligibility_decision(item):
                reject |= not (claimed_products or {""}).issubset(eligibility)
            if claimed_products and not item.conditional:
                facts = reported_outcomes if attributed else outcomes
                for event, status, _, _ in outcome_claims(item):
                    if event in APPLICATION and status in {
                        "done",
                        "not_done",
                        "cancelled",
                        "pending",
                    }:
                        matching = facts[event, status]
                        # Leave implicit product references to the prior stage
                        # check. Explicitly different product evidence cannot transfer.
                        if matching:
                            reject |= not claimed_products.issubset(matching)
                        elif status == "pending" and re.search(
                            r"승인|면제|감면|수급권", item.text
                        ):
                            reject = True
            for match in DATE_TOKEN.finditer(item.text):
                roles = date_uses(item, match.start())
                for kind, value, _, _ in values(Statement(match[0])):
                    if kind != "date":
                        continue
                    if is_debit_date_assertion(item) and value not in debit_dates:
                        reject = True
                    if (
                        PAYMENT_CONFIRM_DEADLINE.search(item.text)
                        and value not in confirmed_payment_review
                    ):
                        if source := generic_payment_due.get(value):
                            reject = True
                            if field in {"action", "follow_up"}:
                                kept.append(f"납부 기한 {match[0]}")
                                if source not in evidence[field]:
                                    evidence[field].append(source)
                    if "visit" in roles and value in cancelled:
                        reject = True
                    if "first" in roles and date_scope[value] == {"recurring"}:
                        reject = True
                    if "recurring" in roles and date_scope[value] == {"first"}:
                        reject = True
            if attributed and REPORTED_CLAIM.search(item.text):
                reject |= not any(source.reported for source in spoken)
            if RANGE.search(item.text):
                # A transition has an ordered before/after pair, whereas a
                # range does not. Recover only the exact pair with spoken direction.
                for change in DRAFT_PAIR.finditer(normalize_amounts(item.text)):
                    if support := transitions.get(change.groups()):
                        reject = True
                        direction, source, confirmed = support
                        before, after = change.groups()
                        if confirmed and all(
                            amount_precisions[amount.replace(",", "")] != {True}
                            for amount in (before, after)
                        ):
                            kept.append(
                                f"예상연금액 {before}에서 {after}으로 {direction} 안내"
                            )
                            if source not in evidence[field]:
                                evidence[field].append(source)
            if reject:
                removed = True
            else:
                kept.append(item.text)
        record[field] = "\n".join(kept)
        if not kept:
            evidence[field] = []
    if family_roles and "action" in record:
        restore_family_amounts(record, evidence, spoken, family_roles)
    return (
        ["근거가 확인되지 않은 주요 결론을 상담이력에서 제외했습니다."]
        if removed
        else []
    )


def restore_family_amounts(record, evidence, spoken, family_roles):
    present = {
        pair
        for value in record.values()
        for sentence in statements(value)
        for pair in amount_roles_in_clause(sentence)
    }
    templates = {
        "base": "기존 예상연금액 월 {}",
        "dependent": "부양가족연금액 {} 추가",
        "total": "월 합계 {} 지급 예상",
    }
    additions = []
    for role, template in templates.items():
        known = {amount for amount, roles in family_roles.items() if role in roles}
        if len(known) != 1:
            continue
        amount = next(iter(known))
        if (amount, role) in present:
            continue
        for turn in spoken:
            if (
                not staff_notice(turn)
                or turn.conditional
                or INVALIDATED.search(turn.text)
                or not FAMILY.search(turn.source)
                or (amount, role) not in amount_roles_in_clause(turn)
            ):
                continue
            match = next(
                (
                    m
                    for m in MONEY.finditer(turn.text)
                    if canonical_money(m[0]) == amount
                ),
                None,
            )
            if match:
                qualifier = (
                    "약 " if re.search(r"약\s*$", turn.text[: match.start()]) else ""
                )
                additions.append(template.format(qualifier + match[0]))
                if turn.source not in evidence["action"]:
                    evidence["action"].append(turn.source)
                break
    record["action"] = "\n".join(filter(None, [record["action"], *additions]))


# Associate each quantity with its nearest preceding label in the same sentence.
AMOUNT_LABEL = re.compile(
    r"(?P<support>지원금|지원액|지원예상액)|(?P<share>본인부담금?|자부담)|(?P<premium>월보험료|전체보험료|총보험료)"
)
DATE_LABEL = re.compile(
    r"(?P<document>(?:서류|자료)(?:를|는|을)?제출|제출기한)|(?P<payment>납부|고지기한|입금기한)|(?P<debit>출금일|출금예정|출금됩)"
)
COMPANION = re.compile(
    r"동반\s*(?:내방|방문)|(?:배우자|남편|아내)\s*(?:와|과)?\s*(?:같이|함께)\s*내방"
)


def labeled_values(text):
    compact = re.sub(r"\s+", "", text)
    for match in MONEY.finditer(compact):
        labels = list(AMOUNT_LABEL.finditer(compact, 0, match.start()))
        if labels and match.start() - labels[-1].end() < 12:
            yield labels[-1].lastgroup, canonical_money(match[0])
    for part in re.split(r"[,;]|하고|이며|이고", compact):
        labels = {m.lastgroup for m in DATE_LABEL.finditer(part)}
        if len(labels) == 1:
            for date in DATE_TOKEN.finditer(part):
                yield next(iter(labels)), date[0]


def decision_support(spoken, sources):
    from fact_pipeline import customer_decisions, choices

    confirmed = customer_decisions(sources)
    for i, item in enumerate(spoken):
        if item.role != "staff":
            continue
        reply = spoken[i + 1] if i + 1 < len(spoken) else None
        accepted = (
            reply
            and reply.role == "customer"
            and re.fullmatch(
                r"(?:네|예|네\s*그렇게\s*해주세요|그렇게\s*해주세요)[.! ]*", reply.text
            )
        )
        if (
            accepted
            and item.text.endswith("?")
            and re.search(r"신청|접수|진행|하시겠", item.text)
        ) or re.search(r"접수했습니다|신청하셨|선택하셨", item.text):
            topics = choices(re.sub(r"\s+", "", item.text))
            if not {"일시납", "분할납부"} <= topics:
                for topic in topics:
                    confirmed.setdefault(topic, True)
    return confirmed
