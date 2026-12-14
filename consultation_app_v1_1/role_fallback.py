"""Speaker-level role assignment for a two-person consultation (v1.6.08-r9).

When the recording has exactly two voices, both belong to the consultation.
Their roles are decided from what each voice says over the whole recording,
so a single unclear sentence cannot leave the rest of the conversation
unselected.
"""

from __future__ import annotations

import re
from collections import Counter

STAFF_CUES = re.compile(
    r"무슨\s*일로|어떻게\s*오셨|신분증|서류|가지고\s*오셨|가져오셨|확인해\s*(?:보고|드리)|"
    r"말씀드릴게요|안내|가능하시|되시는데|되세요|하실\s*건가요|하실까요|드릴까요|드릴게요|"
    r"보내드릴|접수해\s*드|예정입니다|책정|최대\s*\d|이시기\s*때문에|오르시는데|봐드릴게요"
)
CUSTOMER_CUES = re.compile(
    r"하러\s*왔|왔는데요|해\s*주세요|해주세요|어떤\s*서류|될까요|되나요|궁금|가지고\s*왔어요|"
    r"신청할게요|감사합니다|그러면\s*그냥|그럼\s*그냥"
)
SHORT_ANSWER = re.compile(r"^(?:네|예|아니요|아뇨|응|넵)[\s,.!]")
QUESTION_END = re.compile(r"(?:\?|건가요|실까요|하세요\?|나요)\s*$")


def _label(row):
    return row.get("speaker")


def two_party_roles(rows):
    """Return new rows with 직원/민원인 roles for a two-voice recording, or
    None when the recording does not clearly hold two main voices."""
    voices = Counter()
    for row in rows:
        if row.get("speaker_unassigned") or _label(row) in (None, "화자 불명"):
            continue
        voices[_label(row)] += len(row.get("text", ""))
    total = sum(voices.values())
    if len(voices) < 2 or not total:
        return None
    ranked = voices.most_common()
    # A third voice is tolerated only as a brief background remark.
    if any(size / total > 0.08 for _, size in ranked[2:]):
        return None
    first, second = ranked[0][0], ranked[1][0]
    score = {}
    for name in (first, second):
        said = " ".join(r["text"] for r in rows if _label(r) == name)
        score[name] = len(STAFF_CUES.findall(said)) - len(CUSTOMER_CUES.findall(said))
    if score[first] == score[second]:
        return None
    staff = first if score[first] > score[second] else second
    customer = second if staff == first else first

    result = []
    previous = None
    for row in rows:
        label = _label(row)
        role = "직원" if label == staff else "민원인" if label == customer else None
        # A one-word answer right after a question from the same voice is the
        # other person's reply that the recogniser attached to the wrong voice.
        if (
            role
            and previous is not None
            and _label(previous) == label
            and QUESTION_END.search(previous["text"])
            and SHORT_ANSWER.match(row["text"] + " ")
            and len(row["text"]) <= 25
        ):
            role = "민원인" if role == "직원" else "직원"
        updated = dict(row)
        updated["id"] = len(result)
        if role:
            updated["speaker"] = role
            updated["dialogue_role"] = role
            updated["primary_selected"] = True
            updated["background_candidate"] = False
            updated.pop("speaker_unassigned", None)
        else:
            updated["dialogue_role"] = "background"
            updated["primary_selected"] = False
            updated["background_candidate"] = True
        result.append(updated)
        previous = row
    return result
