"""Local launcher: key input is never written to disk."""

import getpass
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path


def main():
    os.chdir(Path(__file__).parent)
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", 8000))
        except OSError:
            print(
                "8000 포트가 이미 사용 중입니다. 기존 서버 창에서 Ctrl+C 후 다시 실행하세요."
            )
            return 1
    if not os.environ.get("OPENAI_API_KEY"):
        print("상담이음 v1.6.02 · API 키는 이 실행 동안만 사용합니다.")
        print("API 키를 입력하세요. 비워두면 음성 분석·초안 생성은 사용할 수 없습니다.")
        key = getpass.getpass("API key (hidden): ").strip()
        if key:
            os.environ["OPENAI_API_KEY"] = key
    if os.getenv("ASR_PROVIDER", "clova") == "clova":
        if not os.getenv("CLOVA_INVOKE_URL"):
            os.environ["CLOVA_INVOKE_URL"] = getpass.getpass(
                "CLOVA Invoke URL (hidden): "
            ).strip()
        if not os.getenv("CLOVA_SECRET_KEY"):
            os.environ["CLOVA_SECRET_KEY"] = getpass.getpass(
                "CLOVA Secret Key (hidden): "
            ).strip()
    import uvicorn

    timer = threading.Timer(1.5, lambda: webbrowser.open("http://127.0.0.1:8000"))
    timer.daemon = True
    timer.start()
    print("http://127.0.0.1:8000 · 종료: 이 창에서 Ctrl+C")
    uvicorn.run("app:app", host="127.0.0.1", port=8000, access_log=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
