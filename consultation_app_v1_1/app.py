"""상담이음 API: 인증된 메모리 녹음 분석, 근거 기반 상담이력·해시태그."""

import asyncio
import hashlib
import logging
from datetime import datetime, timedelta, timezone
from time import perf_counter
import ast
import json
import math
import unicodedata
import copy
import os
import re
import io
import time
import wave
from contextlib import asynccontextmanager
from urllib.parse import unquote
from pathlib import Path
from typing import Literal

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.responses import FileResponse
from access import (
    COOKIE,
    codes,
    developer_codes,
    public_mode,
    validate_config,
    current_user,
    request_user,
    require_access,
    reserve_api_call,
    login_code,
    make_cookie,
    revoke_cookie,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ConfigDict, StrictBool
from audio_processing import prepare_audio, encode_for_api
from refinement import refine_segments, refine_with_neighbors, TERM_RULES, omit_routine
from glossary import all_terms, select_terms
from taxonomy import (
    classification_schema,
    taxonomy_payload,
    unsupported_benefit_labels,
    validate_classifications,
)
from security import JsonBodyLimitMiddleware
import clova_speech
from final_gate import gate_entries
from role_fallback import two_party_roles
from prompts import HISTORY_INSTRUCTION, HASHTAG_INSTRUCTION
from fact_pipeline import FACT_TYPES, collect_and_validate
from critical_preflight import protect_final_history
from consequential_facts import protect_consequential_facts
from acceptance_guard import protect_acceptance
from final_review import review_final_claims
from history_review import collect_holds, hold_unverified_values, relevant_quotes
from record_policy import (
    history_line,
    review_record_grounding,
    review_record_numbers,
    visit_label,
)

ROOT = Path(__file__).parent
MAX_BYTES = 20 * 1024 * 1024
MAX_SECONDS = 900
VERSION = "1.7.0"
BUILD = "release"
SUMMARY_TIMEOUT = 90
PROMPT_VERSION = hashlib.sha256(
    (HISTORY_INSTRUCTION + HASHTAG_INSTRUCTION).encode("utf-8")
).hexdigest()[:8]
KST = timezone(timedelta(hours=9))
LOG = logging.getLogger("consultation")


@asynccontextmanager
async def lifespan(application):
    check_public_config()
    async with httpx.AsyncClient(timeout=600) as client:
        application.state.summary_client = client
        try:
            yield
        finally:
            del application.state.summary_client


app = FastAPI(
    lifespan=lifespan, title="상담이음", docs_url=None, redoc_url=None, openapi_url=None
)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.add_middleware(JsonBodyLimitMiddleware)
admission = asyncio.Semaphore(1)


@app.middleware("http")
async def secure_response(request: Request, call_next):
    from fastapi.responses import JSONResponse

    def harden(response):
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "X-Frame-Options": "DENY",
                "Permissions-Policy": "microphone=(self), camera=(), geolocation=()",
                "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; media-src 'self' blob:; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
            }
        )
        return response

    origin = request.headers.get("origin")
    allowed = {
        str(request.base_url).rstrip("/"),
        os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/"),
    }
    if origin and origin not in allowed:
        return harden(
            JSONResponse({"detail": "같은 주소에서 접속해 주세요."}, status_code=403)
        )
    user = request_user(request)
    if request.url.path in {"/api/transcribe", "/api/summary", "/api/dev/transcribe"}:
        if not user:
            return harden(
                JSONResponse(
                    {
                        "detail": "실제 분석은 체험 코드로 로그인한 뒤 사용할 수 있습니다."
                    },
                    status_code=401,
                )
            )
        received = request.headers.get("x-app-build")
        if not assets_ready() or (received and received != BUILD):
            return harden(
                JSONResponse(
                    {
                        "detail": "서버와 화면 파일 버전이 다릅니다. app.py와 static 폴더 전체를 같은 위치에 반영하고 재배포하세요."
                    },
                    status_code=409,
                )
            )
    protected = request.url.path in {
        "/api/transcribe",
        "/api/summary",
        "/api/dev/transcribe",
    }
    if protected and admission.locked():
        return harden(
            JSONResponse(
                {"detail": "다른 분석을 처리 중입니다. 잠시 후 다시 시도해 주세요."},
                status_code=429,
            )
        )
    token = current_user.set(user or "anonymous")
    try:
        if protected:
            async with admission:
                response = await call_next(request)
        else:
            response = await call_next(request)
    except Exception as error:  # noqa: BLE001 - last line of defence
        # Log only where and what kind of failure: never the transcript or the code.
        LOG.error("unhandled %s on %s", type(error).__name__, request.url.path)
        response = JSONResponse(
            {
                "detail": "처리 중 오류가 발생했습니다. 입력한 내용은 그대로 두고 잠시 후 다시 시도해 주세요."
            },
            status_code=500,
        )
    finally:
        current_user.reset(token)
    return harden(response)


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Framework defaults echo rejected values, including codes and transcript text.
    return JSONResponse(
        {"detail": "요청 형식·입력 길이를 확인해 주세요."}, status_code=422
    )


def check_public_config():
    validate_config()
    if clova_speech.provider() not in {"clova", "openai"}:
        raise RuntimeError("ASR_PROVIDER must be clova or openai.")


def assets_ready():
    try:
        js = (ROOT / "static/app.js").read_text(encoding="utf-8")
        html = (ROOT / "static/index.html").read_text(encoding="utf-8")
        return (
            bool(
                re.search(
                    r"const\s+BUILD\s*=\s*[\"\']"
                    + re.escape(f"{VERSION} · {BUILD}")
                    + r"[\"\']",
                    js,
                )
            )
            and "?v=1.7.0-release" in html
            and 'id="segmentList"' in html
            and 'id="historyEvidence"' in html
        )
    except OSError:
        return False


@app.get("/healthz")
def health():
    return {
        "status": "ok",
        "version": VERSION,
        "build": BUILD,
        "assets_ready": assets_ready(),
    }


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(min_length=1, max_length=256)


@app.post("/api/login")
def login(body: LoginRequest, request: Request):
    from fastapi.responses import JSONResponse

    user = login_code(body.code, request.client.host if request.client else "unknown")
    response = JSONResponse({"ok": True})
    response.set_cookie(
        COOKIE,
        make_cookie(user),
        max_age=4 * 3600,
        httponly=True,
        secure=public_mode(),
        samesite="strict",
    )
    return response


@app.post("/api/logout")
def logout(request: Request):
    from fastapi.responses import JSONResponse

    revoke_cookie(request.cookies.get(COOKIE))
    response = JSONResponse({"ok": True})
    response.delete_cookie(
        COOKIE, secure=public_mode(), httponly=True, samesite="strict"
    )
    return response


@app.get("/")
def home():
    return FileResponse(ROOT / "static/index.html")


@app.get("/api/status")
def status(request: Request):
    return {
        "version": VERSION,
        "build": BUILD,
        "assets_ready": assets_ready(),
        "term_rules": TERM_RULES,
        "hashtag_taxonomy": taxonomy_payload(),
        "auth_required": public_mode() or bool(codes() or developer_codes()),
        "authenticated": bool(request_user(request)),
        "max_seconds": MAX_SECONDS,
        "max_mb": 20,
        "access_role": "developer"
        if (request_user(request) or "").startswith("dev:")
        else "trial",
        "configured": bool(os.getenv("OPENAI_API_KEY"))
        and (
            clova_speech.configured()
            if clova_speech.provider() == "clova"
            else clova_speech.provider() == "openai"
        ),
        "dev_upload_enabled": dev_upload_enabled(request),
        "asr_provider": clova_speech.provider(),
        "asr_calls": 1 if clova_speech.provider() == "clova" else 2,
        "asr_max_calls": 3 if clova_speech.provider() == "clova" else 2,
        "audio_model": "CLOVA Speech"
        if clova_speech.provider() == "clova"
        else os.getenv("DIARIZE_MODEL", "gpt-4o-transcribe-diarize"),
        "text_model": "CLOVA Speech"
        if clova_speech.provider() == "clova"
        else os.getenv("TRANSCRIBE_MODEL", "gpt-transcribe"),
        "summary_model": os.getenv("SUMMARY_MODEL", "gpt-4o-mini"),
    }


def mask_pii(text: str, terms: str = "") -> str:
    patterns = [
        (r"\b\d{6}\s*[-–]?\s*[1-8]\d{6}\b", "[주민번호]"),
        (
            r"(?<!\d)(?:\+82[- .]?)?0?1[016789][- .]?\d{3,4}[- .]?\d{4}(?!\d)",
            "[전화번호]",
        ),
        (r"(?<!\d)0(?:2|[3-6]\d)[- .]?\d{3,4}[- .]?\d{4}(?!\d)", "[전화번호]"),
        (r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[이메일]"),
        (r"(?<!\d)\d{3,6}-\d{2,6}-\d{3,8}(?!\d)", "[식별번호]"),
    ]
    for pattern, replacement in patterns:
        text = re.sub(pattern, replacement, text)
    for term in sorted(set(re.split(r"[,\n]", terms)), key=len, reverse=True):
        if term.strip():
            text = text.replace(term.strip(), "[추가 마스킹]")
    return text


async def api_call(payload):
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(400, "API 키가 없습니다. 서버 환경변수를 설정해 주세요.")
    try:
        reserve_api_call()
        payload["max_completion_tokens"] = 3000
        headers = {"Authorization": f"Bearer {key}", "Accept-Encoding": "identity"}
        url = "https://api.openai.com/v1/chat/completions"
        client = getattr(app.state, "summary_client", None)
        if client is None:
            async with httpx.AsyncClient(timeout=600, headers=headers) as client:
                res = await client.post(url, json=payload)
        else:
            res = await client.post(url, json=payload, headers=headers)
        if res.status_code >= 400:
            messages = {
                401: "API 키 또는 권한을 확인해 주세요.",
                429: "API 크레딧 또는 요청 한도를 확인해 주세요.",
                404: "모델 접근 권한 또는 모델 이름을 확인해 주세요.",
            }
            raise HTTPException(
                502,
                messages.get(
                    res.status_code,
                    f"AI 요청 실패 (HTTP {res.status_code}). 잠시 후 확인해 주세요.",
                ),
            )
        return res.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "AI 서버 응답을 읽지 못했습니다. 네트워크를 확인해 주세요."
        )


async def transcription_call(wav_bytes, mode="text", reserved=False, context_hint=""):
    """One paid request, multipart WAV bytes in memory. No automatic model fallback."""
    key = os.getenv("OPENAI_API_KEY")
    if not key:
        raise HTTPException(400, "OpenAI API 키를 서버에 설정해 주세요.")
    if mode not in {"text", "speakers"}:
        raise HTTPException(400, "전사 방식을 확인하세요.")
    model = (
        os.getenv("DIARIZE_MODEL", "gpt-4o-transcribe-diarize")
        if mode == "speakers"
        else os.getenv("TRANSCRIBE_MODEL", "gpt-transcribe")
    ).strip()
    allowed = (
        {"gpt-4o-transcribe-diarize"}
        if mode == "speakers"
        else {"gpt-transcribe", "gpt-4o-transcribe", "gpt-4o-mini-transcribe"}
    )
    if model not in allowed:
        raise HTTPException(
            400,
            "TRANSCRIBE_MODEL을 전사 전용 모델로 설정해 주세요. 기본값: gpt-transcribe",
        )
    if mode == "speakers":
        # No assumed speaker count, prompt, or temperature in diarization mode.
        fields = [
            ("model", model),
            ("response_format", "diarized_json"),
            ("chunking_strategy", "auto"),
            ("language", "ko"),
        ]
    else:
        terms = select_terms(context_hint)
        fields = [
            ("model", model),
            (
                "prompt",
                "한국어 국민연금 창구 상담. 고유 용어: " + ", ".join(terms)[:1000],
            ),
        ]
        if model == "gpt-transcribe":
            fields += [("languages[]", "ko")] + [("keywords[]", t) for t in terms]
        else:
            fields += [
                ("language", "ko"),
                ("response_format", "json"),
                ("temperature", "0"),
            ]
    audio, filename, mime = await asyncio.to_thread(encode_for_api, wav_bytes)
    if not reserved:
        reserve_api_call()
    try:
        async with httpx.AsyncClient(
            timeout=600,
            headers={"Authorization": f"Bearer {key}", "Accept-Encoding": "identity"},
        ) as client:
            response = await client.post(
                "https://api.openai.com/v1/audio/transcriptions",
                files=[("file", (filename, audio, mime))]
                + [(name, (None, value)) for name, value in fields],
            )
        if response.status_code >= 400:
            messages = {
                400: "전사 API의 입력 형식과 모델 설정을 확인해 주세요.",
                401: "API 키 또는 권한을 확인해 주세요.",
                403: "전사 API 접근 권한을 확인해 주세요.",
                404: "전사 모델 접근 권한을 확인해 주세요. 자동으로 다른 모델을 호출하지 않습니다.",
                429: "API 크레딧 또는 요청 한도를 확인해 주세요.",
            }
            raise HTTPException(
                502,
                messages.get(
                    response.status_code, "전사 API 요청을 완료하지 못했습니다."
                )
                + f" (HTTP {response.status_code})",
            )
        return response.json()
    except (httpx.HTTPError, ValueError):
        raise HTTPException(
            502, "전사 API 응답을 읽지 못했습니다. 자동 재요청 없이 중단했습니다."
        )


def glossary_terms():
    return all_terms()


def review_items(text):
    # Review markers only. Never replace a number, a date, or a negative statement.
    patterns = [
        r"\d[\d,./:\-]*(?:\s*(?:년|월|일|원|개월|개|번|시|분|세))?",
        r"[가-힣]{1,8}\s*(?:개월|만원|천원|월말|일시납|완납)",
        r"[^.\n]{0,15}(?:없|않|아니|못)[^.\n]{0,15}",
    ]
    return list(
        dict.fromkeys(
            m.group(0).strip() for p in patterns for m in re.finditer(p, text)
        )
    )[:40]


def normalize_transcript(text: str) -> str:
    """Read common envelopes without inventing text or confusing annotations with JSON."""
    error = "전사 응답에서 대화 텍스트를 읽지 못했습니다. 음원 길이 때문이라고 판단할 수는 없습니다. (TRANSCRIPT_FORMAT)"
    if not isinstance(text, str) or not text.strip() or len(text) > 60000:
        raise HTTPException(
            502, "전사 결과가 비어 있거나 너무 깁니다. (TRANSCRIPT_LENGTH)"
        )

    def unpack(obj, depth=0):
        if depth > 5:
            raise ValueError()
        if isinstance(obj, str):
            return obj
        if isinstance(obj, list):
            if not obj:
                raise ValueError()
            return "\n".join(unpack(turn, depth + 1) for turn in obj)
        if isinstance(obj, dict):
            for key in (
                "transcription",
                "transcript",
                "segments",
                "utterances",
                "dialogue",
                "dialog",
                "text",
            ):
                if key in obj:
                    value = unpack(obj[key], depth + 1)
                    speaker = obj.get("speaker", obj.get("speaker_id", obj.get("role")))
                    if speaker is not None:
                        label = str(speaker).strip().replace("\n", " ")
                        if not label or len(label) > 30:
                            raise ValueError()
                        if not re.match(
                            r"^(?:화자|speaker|상담|고객|직원)", label, re.I
                        ):
                            label = "화자 " + label
                        return label + ": " + value
                    return value
        raise ValueError()

    value = text.strip()
    for _ in range(5):
        fence = re.fullmatch(
            r"```(?:json|text|plaintext)?\s*\n?(.*?)\n?```", value, re.S | re.I
        )
        if fence:
            value = fence.group(1).strip()
        # [겹침] and [확인 불가] are plain-text annotations, not JSON arrays.
        structured = bool(re.match(r"^(?:\{\s*[\"']|\[\s*[\{\"']|\"|')", value))
        if not structured:
            break
        obj = None
        parsed = False
        try:
            obj = json.loads(value, strict=False)
            parsed = True
        except (ValueError, TypeError):
            try:
                obj = ast.literal_eval(value)
                parsed = True
            except (ValueError, SyntaxError, TypeError, RecursionError):
                pass
        if not parsed:
            # Recover only an intact string with a missing outer closing brace.
            match = re.match(r'^\{\s*"(?:transcription|transcript|text)"\s*:\s*', value)
            if match:
                try:
                    obj, end = json.JSONDecoder(strict=False).raw_decode(
                        value[match.end() :]
                    )
                    tail = value[match.end() + end :].strip()
                    parsed = isinstance(obj, str) and tail in ("", "}")
                except (ValueError, TypeError):
                    pass
        if not parsed:
            raise HTTPException(502, error)
        try:
            updated = unpack(obj).strip()
        except (ValueError, TypeError, RecursionError):
            raise HTTPException(502, error)
        if updated == value:
            break
        value = updated
    if re.match(r"^\{\s*[\"']", value):
        raise HTTPException(502, error)
    value = re.sub(
        r"\\n(?=(?:화자\s*[^:\n]{0,20}|[Ss]peaker\s*[^:\n]{0,20}|상담원|고객|직원)\s*[:：])",
        "\n",
        value,
    )
    value = value.replace("\r\n", "\n").strip()
    if not value or len(value) > 45000:
        raise HTTPException(
            502, "전사 결과가 비어 있거나 너무 깁니다. (TRANSCRIPT_LENGTH)"
        )
    return value


def normalize_audio(data: bytes) -> bytes:
    """Decode a seekable in-memory container; no original audio written to disk."""
    try:
        import av
    except ImportError:
        raise HTTPException(
            503,
            "음원 변환 모듈이 없습니다. 서버 폴더에서 START.bat를 다시 실행해 설치해 주세요. (AUDIO_DEPENDENCY)",
        )
    output = io.BytesIO()
    started = time.monotonic()
    samples = 0
    try:
        with av.open(
            io.BytesIO(data),
            mode="r",
            options={
                # Uploaded containers must not load playlists, remote URLs or local files.
                "format_whitelist": "wav,mp3,mov,matroska,ogg,flac",
                "protocol_whitelist": "pipe",
            },
        ) as source:
            if not source.streams.audio:
                raise HTTPException(
                    400, "음성 트랙이 없는 파일입니다. (AUDIO_NO_TRACK)"
                )
            resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
            with wave.open(output, "wb") as target:
                target.setnchannels(1)
                target.setsampwidth(2)
                target.setframerate(16000)

                def write_frames(frames):
                    nonlocal samples
                    for frame in frames:
                        samples += frame.samples
                        if samples > MAX_SECONDS * 16000:
                            raise HTTPException(
                                400, "15분 이내로 녹음해 주세요. (AUDIO_TOO_LONG)"
                            )
                        # s16 mono plane can have padding beyond valid sample count.
                        target.writeframesraw(
                            bytes(frame.planes[0])[: frame.samples * 2]
                        )

                for frame in source.decode(audio=0):
                    if time.monotonic() - started > 120:
                        raise HTTPException(
                            400,
                            "녹음 변환 시간이 초과되었습니다. 녹음 길이와 서버 상태를 확인해 주세요. (AUDIO_TIMEOUT)",
                        )
                    write_frames(resampler.resample(frame))
                write_frames(resampler.resample(None))
        if not samples:
            raise HTTPException(
                400, "음원에서 재생할 수 있는 소리를 찾지 못했습니다. (AUDIO_EMPTY)"
            )
        return output.getvalue()
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            400,
            "녹음을 읽지 못했습니다. 브라우저에서 재생되는지 확인하고 다시 녹음해 주세요. (AUDIO_DECODE)",
        )


def dev_upload_enabled(request):
    return os.getenv("DEV_AUDIO_UPLOAD") == "1" and (
        request_user(request) or ""
    ).startswith("dev:")


@app.post("/api/dev/transcribe")
async def dev_transcribe(request: Request):
    if not dev_upload_enabled(request):
        raise HTTPException(403, "개발자용 음원 테스트 권한이 필요합니다.")
    return await transcribe(request)


@app.post("/api/transcribe")
async def transcribe(request: Request):
    consent = request.headers.get("x-consent") == "true"
    terms = unquote(request.headers.get("x-mask-terms", ""))
    if len(terms) > 4000:
        raise HTTPException(400, "추가 마스킹 단어는 4,000자 이내로 입력하세요.")
    length = request.headers.get("content-length")
    if length:
        if not length.isdigit():
            raise HTTPException(400, "요청 크기 형식을 확인하세요.")
        if int(length) > MAX_BYTES:
            raise HTTPException(413, "녹음은 20MB 이하로 준비해 주세요.")
    if request.headers.get("x-demo") == "true":
        raise HTTPException(400, "데모 기능은 제공하지 않습니다.")
    require_access(request)
    if not consent:
        raise HTTPException(400, "음성의 외부 API 전송에 동의해 주세요.")
    data = bytearray()
    try:
        async with asyncio.timeout(120):
            async for chunk in request.stream():
                data.extend(chunk)
                if len(data) > MAX_BYTES:
                    raise HTTPException(413, "녹음은 20MB 이하로 준비해 주세요.")
    except TimeoutError:
        raise HTTPException(
            408, "녹음 전송 시간이 초과되었습니다. 연결을 확인해 주세요."
        )
    data = bytes(data)
    if not data:
        raise HTTPException(400, "비어 있는 음원입니다.")
    ext = request.headers.get("x-audio-extension", "").lower()
    if ext not in {".wav", ".mp3", ".m4a", ".mp4", ".webm", ".ogg"}:
        raise HTTPException(400, "지원하지 않는 음원 형식입니다.")
    engine = clova_speech.provider()
    if engine not in {"clova", "openai"}:
        raise HTTPException(400, "서버 음성인식 설정을 확인하세요.")
    if engine == "clova":
        clova_speech.settings()
    # Fixed service policy; end users do not tune DSP or choose ASR engines.
    data = await asyncio.to_thread(normalize_audio, data)
    data, quality = await asyncio.to_thread(prepare_audio, data, "balanced")
    if not os.getenv("OPENAI_API_KEY"):
        raise HTTPException(400, "서버 API 키를 설정하세요.")
    if engine == "clova":
        reserve_api_call(1)
        calls = 1
        result = await clova_speech.recognize(data)
        try:
            converted, scores = clova_speech.convert_segments(result)
            segments = parse_segments(
                converted, "speakers", terms, quality["duration_seconds"]
            )
        except (ValueError, TypeError):
            raise HTTPException(
                502, "CLOVA Speech 발언·화자 결과를 읽지 못했습니다. 녹음을 확인하세요."
            ) from None
        segments = refine_segments(segments)
        for row, score in zip(segments, scores):
            row["confidence"] = score
            if score is not None and score < clova_speech.CONFIDENCE_REVIEW_THRESHOLD:
                row["review_reasons"].append(
                    "CLOVA 인식 신뢰도가 낮은 구간 — 원음 확인"
                )
            if row["speaker"] == "화자 불명":
                row["review_reasons"].append("화자 미확인 — 직접 확인")
        drafted = clova_speech.sentence_candidates(segments)
        ambiguous = False
        reason = "length_limit"
        # v1.7.0: with exactly two voices, both are the consultation.
        two_party = two_party_roles(drafted)
        if two_party is not None:
            drafted = segments = two_party
            reason = "two_party"
        if two_party is None and sum(len(row["text"]) for row in drafted) <= 6500:
            reason = "incomplete_roles"
            for attempt in range(2):
                hints = [
                    [
                        row["speaker"],
                        row.get("dialogue_role", "review"),
                        row.get("start"),
                        row.get("confidence"),
                    ]
                    for row in drafted
                ]
                try:
                    async with asyncio.timeout(20):
                        result = await api_call(
                            {
                                "model": os.getenv("SUMMARY_MODEL", "gpt-4o-mini"),
                                "store": False,
                                "response_format": {"type": "json_object"},
                                "messages": [
                                    {
                                        "role": "system",
                                        "content": clova_speech.TURN_REFINEMENT
                                        + (
                                            "\n재판정: 미확정과 별도 대화로 분류된 행을 다시 검토하라. 섞인 두 흐름의 서로 다른 질문·응답을 확인하고, 주 상담의 이어지는 절차 안내나 결정이 잘못 빠진 경우 복원하라. 이미 주 상담 역할이 붙은 행은 기준점으로 사용하라."
                                            if attempt
                                            else ""
                                        )
                                        + "\n입력 순서별 [화자, 직전 판정, 시작 초, 음성인식 점수]: "
                                        + json.dumps(hints, ensure_ascii=False),
                                    },
                                    {
                                        "role": "user",
                                        "content": json.dumps(
                                            [
                                                mask_pii(row["text"], terms)
                                                for row in drafted
                                            ],
                                            ensure_ascii=False,
                                        ),
                                    },
                                ],
                            }
                        )
                    calls += 1
                    choice = result["choices"][0]
                    if choice.get("finish_reason") != "stop":
                        reason = "incomplete_response"
                        continue
                    proposal = json.loads(choice["message"]["content"])
                    ambiguous = (
                        isinstance(proposal, dict) and proposal.get("ambiguous") is True
                    )
                    if attempt:
                        proposal = clova_speech.keep_classified_turns(drafted, proposal)
                    refined = clova_speech.apply_turns(drafted, proposal)
                    if any("primary_selected" in row for row in refined):
                        reason = "classified"
                        drafted = segments = refined
                        if all(
                            row["dialogue_role"] in ("직원", "민원인")
                            for row in drafted
                        ):
                            break
                    elif not attempt and refined is not drafted:
                        # Keep compatible results as transcript fallback.
                        segments = refined
                except HTTPException:
                    reason = "upstream_error"
                    # Do not retry a rejected or quota-limited upstream request.
                    break
                except TimeoutError:
                    reason = "timeout"
                    continue
                except (ValueError, TypeError, KeyError, IndexError):
                    reason = "invalid_response"
                    continue
        recovered = False
        if not ambiguous and not any(row.get("primary_selected") for row in segments):
            fallback = clova_speech.select_opening_exchange(drafted)
            if fallback is not drafted:
                segments = fallback
                recovered = True
        segments = refine_with_neighbors(segments)
        primary_classified = any("primary_selected" in row for row in segments)
        if not primary_classified:
            for row in segments:
                row["primary_selected"] = False
        return {
            "primary_classified": primary_classified,
            "classification_status": "ambiguous"
            if ambiguous and not primary_classified
            else reason,
            "partial_selection": recovered,
            "transcript": "\n".join(
                f"{'화자 미분류' if row.get('speaker_unassigned') else row['speaker']}: {row['text']}"
                for row in segments
            ),
            "segments": segments,
            "audio_quality": quality,
            "api_calls_reserved": calls,
            "asr_provider": "clova",
            "review_count": sum(bool(row["review_reasons"]) for row in segments),
            "term_change_count": sum(len(row["term_changes"]) for row in segments),
            "asr_refined_count": 0,
            "warning": (
                "AI 역할 판정을 완료하지 못해 근거가 명확한 주 상담 발언을 규칙으로 선택했습니다. 전체 전사에서 누락과 금액을 확인하세요."
                if recovered
                else "주 상담 발언을 선택했습니다. 제외된 발언도 필요하면 확인하세요."
                if primary_classified
                else (
                    "두 상담이 섞여 주 상담을 특정하기 어렵습니다. 포함할 발언을 선택하세요."
                    if ambiguous
                    else "화자 역할을 확인하지 못했습니다. 상담에 포함할 발언을 선택하세요."
                )
            ),
        }

    if (
        os.getenv("DIARIZE_MODEL", "gpt-4o-transcribe-diarize")
        != "gpt-4o-transcribe-diarize"
    ):
        raise HTTPException(400, "서버 화자 모델 설정을 확인하세요.")
    if os.getenv("TRANSCRIBE_MODEL", "gpt-transcribe") not in {
        "gpt-transcribe",
        "gpt-4o-transcribe",
        "gpt-4o-mini-transcribe",
    }:
        raise HTTPException(400, "서버 전사 모델 설정을 확인하세요.")
    reserve_api_call(2)
    result = await transcription_call(data, "speakers", reserved=True)
    try:
        segments = parse_segments(
            result, "speakers", terms, quality["duration_seconds"]
        )
    except (ValueError, TypeError):
        return {
            "transcript": "",
            "raw_response": mask_pii(
                json.dumps(result, ensure_ascii=False)[:60000], terms
            ),
            "needs_format_review": True,
            "audio_quality": quality,
            "api_calls_reserved": 2,
            "asr_provider": "openai",
            "warning": "화자·발언 응답 형식을 확인해 주세요. 자동 요약하지 않습니다.",
        }
    refinement_warning = ""
    try:
        second = await transcription_call(
            data,
            "text",
            reserved=True,
            context_hint="\n".join(row["text"] for row in segments),
        )
        text = second.get("text") if isinstance(second, dict) else None
        if not isinstance(text, str) or not text.strip() or len(text) > 45000:
            raise ValueError()
        segments = await asyncio.to_thread(
            refine_segments, segments, mask_pii(text, terms)
        )
    except (HTTPException, ValueError):
        segments = refine_segments(segments)
        refinement_warning = (
            " 원문 보강 요청을 완료하지 못해 화자 전사와 용어 표기 보정만 표시합니다."
        )
    segments = refine_with_neighbors(segments)
    transcript = "\n".join(f"{row['speaker']}: {row['text']}" for row in segments)
    changes = sum(len(s["term_changes"]) for s in segments)
    flagged = sum(bool(s["review_reasons"]) for s in segments)
    return {
        "transcript": transcript,
        "segments": segments,
        "audio_quality": quality,
        "api_calls_reserved": 2,
        "asr_provider": "openai",
        "review_count": flagged,
        "term_change_count": changes,
        "asr_refined_count": sum(bool(s.get("asr_refined")) for s in segments),
        "warning": "주 상담에 해당하는 화자를 선택하세요. 필요한 발언만 펼쳐 확인할 수 있습니다."
        + refinement_warning,
    }


def parse_segments(result, mode, terms, duration):
    if not isinstance(result, dict):
        raise ValueError()
    if mode == "text":
        text = result.get("text")
        if not isinstance(text, str) or not text.strip() or len(text) > 45000:
            raise ValueError()
        return [
            {
                "id": i,
                "speaker": "화자 불명",
                "start": None,
                "end": None,
                "text": mask_pii(line.strip(), terms),
            }
            for i, line in enumerate(text.splitlines())
            if line.strip()
        ]
    source = result.get("segments")
    if not isinstance(source, list) or not source or len(source) > 3000:
        raise ValueError()
    names = {}
    segments = []
    total = 0
    for item in source:
        if not isinstance(item, dict):
            raise ValueError()
        text = item.get("text")
        speaker = item.get("speaker")
        start = item.get("start")
        end = item.get("end")
        if not isinstance(text, str) or not text.strip():
            raise ValueError()
        if any(
            isinstance(v, bool)
            or not isinstance(v, (int, float))
            or not math.isfinite(v)
            for v in (start, end)
        ):
            raise ValueError()
        if start < 0 or end < start or end > duration + 2:
            raise ValueError()
        if speaker is not None and not isinstance(speaker, str):
            raise ValueError()
        label = "화자 불명"
        if isinstance(speaker, str) and speaker.strip():
            if speaker not in names:
                names[speaker] = f"화자 {len(names) + 1}"
            label = names[speaker]
        total += len(text)
        if total > 45000:
            raise ValueError()
        segments.append(
            {
                "id": len(segments),
                "speaker": label,
                "start": round(start, 3),
                "end": round(end, 3),
                "text": mask_pii(text.strip(), terms),
            }
        )
    return segments


class SummaryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transcript: str = Field(min_length=1, max_length=45000)
    visit_mode: Literal["auto", "self", "proxy", "companion", "phone"] = "auto"
    terms: str = Field(default="", max_length=4000)
    reviewed: StrictBool = False
    is_complaint: StrictBool = False


FIELDS = {
    "visit_status": "본인 내방 여부",
    "request": "민원 요지",
    "action": "상담 진행 내용",
    "category": "문의 유형",
    "follow_up": "후속 일정",
    "uncertainties": "확인 필요 사항",
}
STRING_OBJECT = {
    "type": "object",
    "properties": {k: {"type": "string"} for k in FIELDS},
    "required": list(FIELDS),
    "additionalProperties": False,
}
STRING_OBJECT["properties"]["visit_status"] = {
    "type": "string",
    "enum": ["본인내방", "대리내방", "동반내방", "전화상담", "확인 필요"],
}
EVIDENCE_SCHEMA = {
    "type": "object",
    "properties": {k: {"type": "array", "items": {"type": "string"}} for k in FIELDS},
    "required": list(FIELDS),
    "additionalProperties": False,
}
SCHEMA = {
    "type": "object",
    "properties": {"record": STRING_OBJECT, "evidence": EVIDENCE_SCHEMA},
    "required": ["record", "evidence"],
    "additionalProperties": False,
}


def source_rows(transcript):
    return {
        f"S{i + 1}": line.strip()
        for i, line in enumerate(
            line for line in transcript.splitlines() if line.strip()
        )
    }


def checked_record(
    result: dict, transcript: str, terms: str, sources=None, fields=None
):
    fields = FIELDS if fields is None else fields
    if not isinstance(result, dict) or set(result) != {"record", "evidence"}:
        raise ValueError()
    record = result["record"]
    evidence = result["evidence"]
    if (
        not isinstance(record, dict)
        or not isinstance(evidence, dict)
        or set(record) != set(fields)
        or set(evidence) != set(fields)
    ):
        raise ValueError()
    sources = source_rows(transcript) if sources is None else sources

    def normalized(value):
        return re.sub(r"\s+", "", unicodedata.normalize("NFC", value)).replace(
            "：", ":"
        )

    warnings = []
    for key in fields:
        if (
            not isinstance(record[key], str)
            or not isinstance(evidence[key], list)
            or any(not isinstance(q, str) for q in evidence[key])
        ):
            raise ValueError()
        quotes = []
        for reference in evidence[key]:
            reference = reference.strip()
            if reference in sources:
                quote = sources[reference]
            elif reference and reference in transcript:
                quote = reference
            else:
                # Compatibility with copied quotes: accept whitespace differences only.
                # Return the actual original source text, never an invented quotation.
                needle = normalized(reference)
                quote = next(
                    (
                        line
                        for line in sources.values()
                        if needle and needle in normalized(line)
                    ),
                    None,
                )
            if quote and quote not in quotes:
                quotes.append(quote)
        allowed_absence = {
            "visit_status": {"본인내방"},
            "follow_up": {"추가 일정 언급 없음"},
            "uncertainties": {"추가 확인사항 언급 없음"},
        }
        if not record[key].strip() or (
            record[key].strip() != "확인 필요"
            and not quotes
            and record[key].strip() not in allowed_absence.get(key, set())
        ):
            record[key] = "확인 필요"
            warnings.append(fields[key] + ": 근거 발언을 확인해 주세요.")
        evidence[key] = [mask_pii(q, terms) for q in quotes]
    return record, evidence, warnings


def summary_request(sources, is_complaint):
    instruction = HISTORY_INSTRUCTION + json.dumps(FIELDS, ensure_ascii=False)
    fields = dict(FIELDS)
    schema = copy.deepcopy(SCHEMA)
    schema["properties"]["classifications"] = classification_schema()
    schema["required"].append("classifications")
    instruction += (
        " " + HASHTAG_INSTRUCTION + json.dumps(taxonomy_payload(), ensure_ascii=False)
    )
    if is_complaint:
        fields["complaint_reason"] = "불만 사유"
        instruction += " 이 상담은 불만 민원으로 지정되었다. complaint_reason에는 선택된 발언에 실제로 나타난 구체적인 불만 원인만 요약한다. 말투나 불만 체크 자체를 근거로 잘못·책임·감정을 추정하지 마라. 원인 발언이 없으면 빈 문자열, 근거는 빈 배열이다."
        schema["properties"]["record"]["properties"]["complaint_reason"] = {
            "type": "string"
        }
        schema["properties"]["record"]["required"].append("complaint_reason")
        schema["properties"]["evidence"]["properties"]["complaint_reason"] = {
            "type": "array",
            "items": {"type": "string"},
        }
        schema["properties"]["evidence"]["required"].append("complaint_reason")
    reference = {"type": "string"}
    if len(sources) <= 900:
        reference["enum"] = list(sources)
    schema["$defs"] = {"source_ref": reference}
    for field in fields:
        schema["properties"]["evidence"]["properties"][field]["items"] = {
            "$ref": "#/$defs/source_ref"
        }
    schema["properties"]["facts"] = {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "text": {"type": "string"},
                "kind": {"type": "string", "enum": list(FACT_TYPES)},
                "quote": {"type": "string"},
                "source_id": {"$ref": "#/$defs/source_ref"},
            },
            "required": ["text", "quote", "source_id", "kind"],
            "additionalProperties": False,
        },
    }
    schema["required"].append("facts")
    source_payload = json.dumps(
        [{"id": key, "text": value} for key, value in sources.items()],
        ensure_ascii=False,
    )
    payload = {
        "model": os.getenv("SUMMARY_MODEL", "gpt-4o-mini"),
        "store": False,
        "messages": [
            {"role": "system", "content": instruction},
            {"role": "user", "content": source_payload},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "consultation_record",
                "strict": True,
                "schema": schema,
            },
        },
    }
    return fields, payload


def parse_summary(result, masked, terms, sources, fields):
    try:
        choice = result["choices"][0]
        if choice.get("finish_reason") != "stop":
            raise ValueError()
        output = json.loads(choice["message"]["content"])
        output_keys = {"record", "evidence", "classifications"}
        if not isinstance(output, dict) or set(output) not in (
            output_keys,
            output_keys | {"facts"},
        ):
            raise ValueError()
        classifications, hashtags, tag_warnings = validate_classifications(
            output["classifications"], sources
        )
        classifications, hashtags = drop_shadow_payment_tag(
            classifications, hashtags, sources
        )
        record, evidence, warnings = checked_record(
            {"record": output["record"], "evidence": output["evidence"]},
            masked,
            terms,
            sources,
            fields,
        )
        warnings.extend(tag_warnings)
        facts = output.get("facts", [])
        if not isinstance(facts, list):
            raise ValueError()
    except (ValueError, TypeError, KeyError, IndexError):
        raise HTTPException(
            502, "완전한 상담이력 초안을 받지 못했습니다. 입력과 모델을 확인해 주세요."
        )
    return record, evidence, warnings, facts, classifications, hashtags


def drop_shadow_payment_tag(classifications, hashtags, sources):
    """An 추납/반납 consultation is not also a 지역·임의 payment one unless
    the conversation is about that payment itself."""
    spoken = " ".join(str(line) for line in sources.values())
    if not re.search(r"추납|반납", spoken) or re.search(
        r"자동\s*이체|지역\s*가입|임의\s*가입|고지서|미납|체납", spoken
    ):
        return classifications, hashtags
    ids = [c.get("id") if isinstance(c, dict) else None for c in classifications]
    if (
        "payment-local-voluntary" not in ids
        or "payment-repayment-additional" not in ids
    ):
        return classifications, hashtags
    kept = [
        c
        for c in classifications
        if not (isinstance(c, dict) and c.get("id") == "payment-local-voluntary")
    ]
    return kept, [tag for tag in hashtags if "임의납부" not in tag]


def finalize_summary(draft, masked, sources, body):
    record, evidence, warnings, facts, classifications, hashtags = draft
    draft_record = record.copy()
    draft_evidence = {key: quotes[:] for key, quotes in evidence.items()}
    warnings.extend(review_record_grounding(record, evidence))
    warnings.extend(
        collect_and_validate(record, evidence, facts, sources, omit_routine)
    )
    unsupported = set(unsupported_benefit_labels(record["category"], sources))
    if unsupported:
        record["category"] = " · ".join(
            part.strip()
            for part in re.split(r"[·,/]+", record["category"])
            if part.strip() and not any(label in part for label in unsupported)
        )
        warnings.append("근거 발언에 없는 급여 유형을 초안에서 제외했습니다.")
    uncertainty = omit_routine(record["uncertainties"], uncertainties=True)
    record["uncertainties"] = uncertainty or "추가 확인사항 언급 없음"
    record = {
        k: mask_pii(v if k == "action" else v.replace("\n", " "), body.terms).replace(
            "/", "·"
        )
        for k, v in record.items()
    }
    record["visit_status"], evidence["visit_status"], basis = visit_label(
        record["visit_status"], evidence["visit_status"], masked, body.visit_mode
    )
    warnings = [w for w in warnings if not w.startswith(FIELDS["visit_status"] + ":")]
    if review_record_numbers(record, masked):
        warnings.append("초안의 금액 또는 개월 수를 근거 발언에서 확인해 주세요.")
    warnings.extend(protect_final_history(record, evidence, sources))
    warnings.extend(protect_consequential_facts(record, evidence, sources))
    warnings.extend(protect_acceptance(record, evidence, sources))
    review_items = []
    warnings.extend(review_final_claims(record, evidence, sources, review_items))
    hold_unverified_values(record, sources, review_items)
    collect_holds(draft_record, record, evidence, draft_evidence, review_items)
    # Re-mask all response evidence, including quotes added by recovery stages.
    evidence = {
        key: [mask_pii(quote, body.terms) for quote in quotes]
        for key, quotes in evidence.items()
    }
    for item in review_items:
        item["evidence"] = [mask_pii(quote, body.terms) for quote in item["evidence"]]
        item["original"] = mask_pii(item["original"], body.terms)
    entries = []
    history_line(
        record, is_complaint=body.is_complaint, hashtags=hashtags, entries=entries
    )
    # v1.7.0: one final gate over the displayed items. It removes unsupported
    # items, restores staff statements in their own words, merges repeats and
    # writes relative dates as calendar dates.
    entries, gate_warnings = gate_entries(
        entries, sources, evidence, is_complaint=body.is_complaint
    )
    warnings.extend(gate_warnings)
    evidence = {
        key: [mask_pii(quote, body.terms) for quote in quotes]
        for key, quotes in evidence.items()
    }
    entries = [
        {
            "text": mask_pii(entry["text"], body.terms),
            "fields": entry.get("fields", ["action"]),
        }
        for entry in entries
    ]
    tags = " ".join(dict.fromkeys(hashtags))
    line = " / ".join(entry["text"] for entry in entries) + (
        "\n\n" + tags if tags else ""
    )
    shown = {entry["text"] for entry in entries}
    review_items = [item for item in review_items if item.get("text") in shown]
    evidence_groups = [
        {"label": FIELDS.get(key, "불만 사유"), "evidence": quotes}
        for key, quotes in evidence.items()
        if quotes
    ]
    # The optional "확인 필요 사항" field alone is not a reason to warn.
    warnings = list(
        dict.fromkeys(
            w
            for w in warnings
            if w != FIELDS["uncertainties"] + ": 근거 발언을 확인해 주세요."
        )
    )
    for entry in entries:
        keys = entry.pop("fields")
        quotes = list(dict.fromkeys(quote for key in keys for quote in evidence[key]))
        refs, scope = relevant_quotes(entry["text"], quotes)
        entry["evidence"] = refs
        entry["scope"] = scope
    return {
        "record": record,
        "line": line,
        "evidence": evidence,
        "evidence_groups": evidence_groups,
        "evidence_entries": entries,
        "review_items": review_items,
        "warnings": warnings,
        "visit_basis": basis,
        "classifications": classifications,
        "hashtags": hashtags,
    }


@app.post("/api/summary")
async def summary(body: SummaryRequest, request: Request, response: Response):
    require_access(request)
    if not body.reviewed:
        raise HTTPException(400, "개인정보와 대상 화자를 먼저 확인해 주세요.")
    masked = mask_pii(body.transcript, body.terms)
    if not masked.strip():
        raise HTTPException(400, "대상 대화를 입력해 주세요.")
    sources = source_rows(masked)
    fields, payload = summary_request(sources, body.is_complaint)
    start = perf_counter()
    try:
        async with asyncio.timeout(SUMMARY_TIMEOUT):
            result = await api_call(payload)
    except TimeoutError:
        raise HTTPException(
            504,
            "AI 응답이 지연되고 있습니다. 전사는 그대로 두고 잠시 후 다시 생성해 주세요.",
        )
    after_model = perf_counter()
    draft = parse_summary(result, masked, body.terms, sources, fields)
    output = finalize_summary(draft, masked, sources, body)
    # Which model, prompt and build produced this draft, for later review.
    output["meta"] = {
        "version": VERSION,
        "build": BUILD,
        "model": payload.get("model"),
        "prompt_version": PROMPT_VERSION,
        "generated_at": datetime.now(KST).strftime("%Y-%m-%d %H:%M"),
    }
    response.headers["Server-Timing"] = (
        f"model;dur={(after_model - start) * 1000:.1f}, "
        f"postprocess;dur={(perf_counter() - after_model) * 1000:.1f}"
    )
    return output
