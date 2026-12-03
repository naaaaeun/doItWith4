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
        value = informative(record.get(key, ""))
        if key == "visit_status" and not value:
            value = "본인내방"
        normalized = re.sub(r"\s+", "", value)
        if value and normalized not in seen:
            parts.append(value)
            seen.add(normalized)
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
    return line + ("\n" + tags if tags else "")
