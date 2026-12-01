# Render 배포 — v1.2

[V1_2_BRANCH_TEST.md](V1_2_BRANCH_TEST.md)에 브랜치 생성, 앱 업로드, 별도 테스트 서비스, 환경변수, 확인 후 main 반영 순서를 정리했습니다.

수동 배포는 Root Directory consultation_app_v1_1, Python 3, Build Command `pip install -r requirements.txt`, Start Command `uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1 --limit-concurrency 8 --no-access-log`입니다.
TRANSCRIBE_MODEL=gpt-transcribe를 추가합니다. 기존 AUDIO_MODEL은 사용하지 않습니다. 키는 전사 요청과 요약 요청 권한이 모두 필요합니다.

render.yaml은 저장소 루트에 앱과 함께 둔 Blueprint용입니다. 기존 하위 폴더를 쓰는 수동 Web Service는 위 경로 설정을 유지하세요.
