"""CLOVA Speech long-form synchronous transcription adapter."""

import json
import math
import os
import re
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException

from glossary import all_terms

CONFIDENCE_REVIEW_THRESHOLD = 0.75


def provider():
    return os.getenv("ASR_PROVIDER", "clova").strip().lower()


def settings():
    endpoint = os.getenv("CLOVA_INVOKE_URL", "").strip().rstrip("/")
    key = os.getenv("CLOVA_SECRET_KEY", "").strip()
    try:
        url = urlsplit(endpoint)
    except ValueError:
        raise HTTPException(
            400, "서버의 CLOVA Speech Invoke URL을 확인하세요."
        ) from None
    if (
        url.scheme != "https"
        or url.netloc != "clovaspeech-gw.ncloud.com"
        or not re.fullmatch(r"/external/v1/[0-9]+/[A-Za-z0-9_-]+", url.path)
        or url.query
        or url.fragment
        or not key
        or any(c.isspace() for c in key)
    ):
        raise HTTPException(
            400, "서버의 CLOVA Speech Invoke URL과 Secret Key를 확인하세요."
        )
    return endpoint, key


def configured():
    try:
        settings()
        return True
    except (HTTPException, ValueError):
        return False


async def recognize(wav_bytes):
    endpoint, key = settings()
    terms = list(dict.fromkeys(t for t in all_terms() if len(t.replace(" ", "")) >= 2))
    params = {
        "language": "ko-KR",
        "completion": "sync",
        "wordAlignment": False,
        "fullText": True,
        "noiseFiltering": True,
        "resultToObs": False,
        "diarization": {"enable": True},
        "sed": {"enable": False},
        "boostings": [{"words": ", ".join(terms), "weight": 1}],
    }
    try:
        async with httpx.AsyncClient(
            timeout=600,
            follow_redirects=False,
            headers={"X-CLOVASPEECH-API-KEY": key, "Accept-Encoding": "identity"},
        ) as client:
            response = await client.post(
                endpoint + "/recognizer/upload",
                files={
                    "media": ("consultation.wav", wav_bytes, "audio/wav"),
                    "params": (
                        None,
                        json.dumps(params, ensure_ascii=False),
                        "application/json",
                    ),
                },
            )
        if response.status_code != 200:
            raise HTTPException(
                502,
                f"CLOVA Speech 요청 실패 (HTTP {response.status_code}). 도메인 설정·이용 한도를 확인하세요.",
            )
        payload = response.json()
        if not isinstance(payload, dict) or payload.get("result") != "COMPLETED":
            raise HTTPException(
                502,
                "CLOVA Speech 인식이 완료되지 않았습니다. 도메인과 이용 한도를 확인하세요.",
            )
        return payload
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502,
            "CLOVA Speech 응답을 처리하지 못했습니다. 연결과 도메인 설정을 확인하세요.",
        ) from None


def convert_segments(payload):
    """Convert documented millisecond segments into the existing ASR contract."""
    rows = payload.get("segments")
    if not isinstance(rows, list) or not rows or len(rows) > 3000:
        raise ValueError("Missing segments")
    converted, scores = [], []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid segment")
        text = row.get("text")
        if not isinstance(text, str):
            raise ValueError("Invalid text")
        if not text.strip():
            continue
        start, end = row.get("start"), row.get("end")
        if any(
            type(v) not in (int, float) or not math.isfinite(v) for v in (start, end)
        ):
            raise ValueError("Invalid timestamps")
        speaker = row.get("speaker") or row.get("diarization") or {}
        if not isinstance(speaker, dict):
            raise ValueError("Invalid speaker")
        label = speaker.get("label")
        if label is not None and not isinstance(label, str):
            raise ValueError("Invalid speaker label")
        converted.append(
            {"speaker": label, "start": start / 1000, "end": end / 1000, "text": text}
        )
        confidence = row.get("confidence")
        scores.append(
            float(confidence)
            if type(confidence) in (int, float) and 0 <= confidence <= 1
            else None
        )
    if not converted:
        raise ValueError("No spoken text")
    return {"segments": converted}, scores
