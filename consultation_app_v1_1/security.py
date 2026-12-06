"""Bound JSON bodies before framework parsing, including chunked requests."""

import asyncio
from time import monotonic
from starlette.responses import JSONResponse


class JsonBodyLimitMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        limits = {"/api/login": 4096, "/api/summary": 512 * 1024}
        limit = limits.get(scope.get("path"))
        if scope["type"] != "http" or scope.get("method") != "POST" or not limit:
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        length = headers.get(b"content-length")
        if length is not None:
            try:
                amount = int(length)
                if amount < 0:
                    raise ValueError()
            except ValueError:
                return await JSONResponse(
                    {"detail": "요청 크기 형식을 확인하세요."}, status_code=400
                )(scope, receive, send)
            if amount > limit:
                return await self.reject(scope, receive, send)
        payload = bytearray()
        total = 0
        deadline = monotonic() + 30
        while True:
            try:
                remaining = deadline - monotonic()
                if remaining <= 0:
                    raise TimeoutError()
                event = await asyncio.wait_for(receive(), timeout=remaining)
            except TimeoutError:
                return await JSONResponse(
                    {"detail": "입력 전송 시간이 초과되었습니다."}, status_code=408
                )(scope, receive, send)
            if event["type"] == "http.disconnect":
                return
            body = event.get("body", b"")
            total += len(body)
            if total > limit:
                return await self.reject(scope, receive, send)
            payload.extend(body)
            if not event.get("more_body", False):
                break
        delivered = False

        async def replay():
            nonlocal delivered
            if not delivered:
                delivered = True
                return {
                    "type": "http.request",
                    "body": bytes(payload),
                    "more_body": False,
                }
            return await receive()

        await self.app(scope, replay, send)

    async def reject(self, scope, receive, send):
        await JSONResponse(
            {"detail": "입력 데이터가 허용 크기를 초과했습니다."}, status_code=413
        )(scope, receive, send)
