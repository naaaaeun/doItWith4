"""Check consequential claims at the boundary before presenting the history."""

from collections import defaultdict
import re

from outcome_validation import (
    ACCEPTED_OFFER,
    ALTERNATIVE,
    AMENDED,
    AMOUNT_CHANGE,
    DATE_TOKEN,
    REPORTED_PREFIX,
    Statement,
    outcome_claims,
    staff_notice,
    statements,
    values,
)
from record_policy import MONEY, normalize_amounts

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
ACCOUNT = re.compile(r"(?:새|신규|기존)\s*계좌|자동\s*이체")
ACCOUNT_APPLIED = re.compile(
    r"이미\s*적용|적용\s*완료|적용됐|적용됨|적용되었|적용했습니다|반영됐|반영됨"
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
    transitions = {}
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
            if (
                ACCOUNT.search(item.text)
                and ACCOUNT_APPLIED.search(item.text)
                and not item.conditional
            ):
                if not re.search(r"예정|않|안\s*(?:됐|됨)|없|여부", item.text):
                    reject |= not applied_account
            for amount, approximate in money_precision(item):
                reject |= not approximate and amount_precisions[amount] == {True}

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
    return (
        ["근거가 확인되지 않은 주요 결론을 상담이력에서 제외했습니다."]
        if removed
        else []
    )
