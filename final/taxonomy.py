"""Approved consultation taxonomy and source-backed hashtag validation.

The taxonomy describes topics discussed, not a decision about eligibility or payment.
Only selected transcript rows may support an automatic label.
"""

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Topic:
    id: str
    group: str
    label: str
    guidance: str


TOPICS = (
    Topic(
        "qualification-workplace",
        "자격상담",
        "사업장",
        "사업장의 성립·적용·탈퇴 등 사업장 자체의 자격 업무",
    ),
    Topic(
        "qualification-workplace-member",
        "자격상담",
        "사업장가입자",
        "근로자의 사업장가입 자격 취득·상실·변경",
    ),
    Topic(
        "qualification-local-member",
        "자격상담",
        "지역가입자",
        "지역가입 자격·전환·변경",
    ),
    Topic(
        "qualification-foreign-member",
        "자격상담",
        "외국인가입자",
        "외국인의 국민연금 가입 자격",
    ),
    Topic(
        "qualification-voluntary-member",
        "자격상담",
        "임의(계속)가입자",
        "임의가입 또는 임의계속가입의 자격·신청·탈퇴",
    ),
    Topic(
        "qualification-unemployment-credit",
        "자격상담",
        "실업크레딧",
        "실업크레딧 신청·가입기간 인정",
    ),
    Topic(
        "qualification-membership-history",
        "자격상담",
        "가입내역안내",
        "가입 이력·가입기간·가입내역 확인",
    ),
    Topic(
        "payment-workplace",
        "납부상담",
        "사업장 납부",
        "사업장 보험료의 납부·고지·미납·정산",
    ),
    Topic(
        "payment-local-voluntary",
        "납부상담",
        "지역/임의납부",
        "지역·임의가입자의 보험료 납부·자동이체·고지·지원",
    ),
    Topic(
        "payment-repayment-additional",
        "납부상담",
        "반납금/추납보험료",
        "반납금이나 추납보험료의 신청·납부",
    ),
    Topic(
        "benefit-old-age", "급여상담", "노령연금", "노령연금의 청구·지급·연기·조기 수령"
    ),
    Topic("benefit-disability", "급여상담", "장애연금", "장애연금의 청구·심사·지급"),
    Topic("benefit-survivor", "급여상담", "유족연금", "유족연금의 청구·수급권·지급"),
    Topic(
        "benefit-lump-sum",
        "급여상담",
        "반환(사망)일시금",
        "반환일시금 또는 사망일시금의 청구·지급",
    ),
    Topic(
        "benefit-follow-up",
        "급여상담",
        "사후관리",
        "연금 수급 후 수급권·변동사항·확인·정지 관리. 일반적인 후속 약속과 구별",
    ),
    Topic(
        "benefit-recovery",
        "급여상담",
        "환수금 및 구상금",
        "환수금 또는 구상금의 결정·납부·이의",
    ),
)
TOPIC_BY_ID = {topic.id: topic for topic in TOPICS}
# These benefit labels name distinct payments. An adjacent subject such as a
# dependent pension amount does not establish a survivor benefit discussion.
DIRECT_BENEFIT_EVIDENCE = {
    "benefit-old-age": re.compile(r"노령\s*연금|조기\s*(?:노령\s*)?연금"),
    "benefit-survivor": re.compile(
        r"유족\s*연금|(?:배우자|가족|가입자|수급자)(?:가|의)?\s*(?:사망|돌아가)"
        r"[^.!?。]{0,45}(?:연금|수급권)"
    ),
    "benefit-disability": re.compile(r"장애\s*연금|장애\s*(?:수급권|급여)"),
    "benefit-lump-sum": re.compile(r"(?:반환|사망)\s*일시금"),
}


def taxonomy_payload():
    return [
        {"id": t.id, "group": t.group, "label": t.label, "scope": t.guidance}
        for t in TOPICS
    ]


def hashtag(label):
    """Keep approved Korean labels readable while making a copyable hashtag."""
    return "#" + re.sub(r"[()\s/]+", "", label)


def classification_schema():
    return {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "topic_id": {"type": "string", "enum": list(TOPIC_BY_ID)},
                "source_ids": {
                    "type": "array",
                    "items": {"$ref": "#/$defs/source_ref"},
                },
            },
            "required": ["topic_id", "source_ids"],
            "additionalProperties": False,
        },
    }


def unsupported_benefit_labels(category, sources):
    """Remove labels of benefits with neither a literal nor a descriptive anchor."""
    for topic_id, pattern in DIRECT_BENEFIT_EVIDENCE.items():
        label = TOPIC_BY_ID[topic_id].label
        if label in category and not any(
            pattern.search(source) for source in sources.values()
        ):
            yield label


def validate_classifications(value, sources):
    """Reject malformed output; drop unsupported labels, deduplicate exact topics.

    Source identity validation prevents invented references. Semantic accuracy still
    requires review: a real source ID alone cannot prove that a classification is right.
    """
    if not isinstance(value, list) or len(value) > 32:
        raise ValueError("Invalid classifications")
    accepted = {}
    warnings = []
    for item in value:
        if not isinstance(item, dict) or set(item) != {"topic_id", "source_ids"}:
            raise ValueError("Invalid classification fields")
        topic_id = item["topic_id"]
        refs = item["source_ids"]
        if not isinstance(topic_id, str) or topic_id not in TOPIC_BY_ID:
            raise ValueError("Unapproved topic")
        if (
            not isinstance(refs, list)
            or len(refs) > 1000
            or any(not isinstance(ref, str) for ref in refs)
        ):
            raise ValueError("Invalid topic evidence")
        if not refs or any(ref not in sources for ref in refs):
            warnings.append("근거 발언을 확인하지 못한 해시태그를 제외했습니다.")
            continue
        if (
            requirement := DIRECT_BENEFIT_EVIDENCE.get(topic_id)
        ) is not None and not any(requirement.search(sources[ref]) for ref in refs):
            warnings.append(
                "해당 급여가 근거 발언에 나타나지 않아 해시태그를 제외했습니다."
            )
            continue
        if topic_id not in accepted:
            accepted[topic_id] = []
        for ref in refs:
            if ref not in accepted[topic_id]:
                accepted[topic_id].append(ref)
    rows = []
    tags = []
    # Use business taxonomy order rather than a nondeterministic model order.
    for topic in TOPICS:
        if topic.id not in accepted:
            continue
        group_tag = hashtag(topic.group)
        detail_tag = hashtag(topic.label)
        for tag in (group_tag, detail_tag):
            if tag not in tags:
                tags.append(tag)
        rows.append(
            {
                "id": topic.id,
                "group": topic.group,
                "label": topic.label,
                "group_tag": group_tag,
                "tag": detail_tag,
                "source_ids": accepted[topic.id],
                "evidence": [sources[ref] for ref in accepted[topic.id]],
            }
        )
    return rows, tags, list(dict.fromkeys(warnings))
