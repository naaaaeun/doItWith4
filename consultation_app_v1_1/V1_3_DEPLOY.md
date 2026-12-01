> 이전 v1.3 안내입니다. 현재 수정본은 [V1_3_1_FIX.md](V1_3_1_FIX.md)를 따르세요.

# v1.3 테스트 브랜치 및 배포

## 비교 체크박스가 안 보일 때

이전 v1.2 소스에는 해당 항목이 있습니다. 현재 배포 화면이 다르면 배포 브랜치·커밋·Root Directory 또는 캐시를 확인합니다. 실제 사이트를 확인하지 않은 상태에서 원인을 하나로 단정할 수는 없습니다.

v1.3 배포 후에는 화면 상단에 **화면 1.3 · diarized-review-1 / 서버 1.3**이 표시되고, 주소 뒤 /healthz에는 version 1.3 / build diarized-review-1이 나와야 합니다. 이번 메모리 유지 체크박스는 녹음 설정 영역에 기본 체크 상태로 표시됩니다.

## 1. GitHub

1. main에서 새 브랜치 test/v1.3-speakers 생성.
2. ZIP 압축 해제. 내부 consultation_app_v1_1 폴더의 **내용물 전체**를 저장소의 기존 consultation_app_v1_1 폴더 안에 업로드.
3. 같은 폴더를 한 겹 더 만들지 않습니다. ZIP 자체를 올리지 않습니다.
4. 커밋 예시: feat: 화자별 발언 검토와 15분 브라우저 녹음 적용.
5. 아직 main으로 병합하지 않습니다.

핵심 파일: app.py, audio_processing.py, requirements.txt, static/index.html, static/app.js, static/style.css. 일부 파일만 교체하지 말고 전체를 반영하세요. 실제 API 키·접근 코드·녹음은 올리지 않습니다.

## 2. Render

기존 테스트 서비스가 있으면 그 서비스의 Branch를 test/v1.3-speakers로 바꿉니다. 운영 main 서비스는 그대로 둡니다. 테스트 서비스가 없으면 같은 저장소로 Web Service를 하나 만듭니다.

- Branch: test/v1.3-speakers
- Root Directory: consultation_app_v1_1
- Language: Python 3
- Build Command: pip install -r requirements.txt
- Start Command: uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1 --limit-concurrency 8 --no-access-log
- Instance Type: Free
- Health Check Path: /healthz

기존 환경변수 PUBLIC_DEPLOYMENT, OPENAI_API_KEY, TEST_ACCESS_CODES, DEVELOPER_ACCESS_CODES, SESSION_SECRET, DAILY_API_LIMIT, USER_DAILY_API_LIMIT, USER_MINUTE_API_LIMIT, PYTHON_VERSION을 유지하고 아래 모델 값을 설정합니다.

| KEY | VALUE |
|---|---|
| DIARIZE_MODEL | gpt-4o-transcribe-diarize |
| TRANSCRIBE_MODEL | gpt-transcribe |
| SUMMARY_MODEL | gpt-4o-mini |

TRANSCRIBE_MODEL을 diarize 모델로 바꾸는 것이 아니라 **DIARIZE_MODEL을 따로 추가**합니다.

API 키에는 /v1/audio/transcriptions 및 /v1/chat/completions 요청 권한이 필요합니다. 모델 권한은 프로젝트 설정도 확인합니다. 새 테스트 서비스를 만들면 SESSION_SECRET은 새 값으로 생성합니다.

Save, rebuild/deploy. Public Git Repository 연결이면 이후 새 커밋도 Manual Deploy → Deploy latest commit으로 반영합니다. Ctrl+F5 후 화면/서버 버전을 확인합니다.

## 3. 사용과 확인

1. 개발자 코드 로그인. 성공 알림이 3초 후 사라지는지 확인.
2. 마이크 선택과 외부 전송 동의. 파일 선택·데모·JSON 다운로드가 없는지 확인.
3. 전사 방식은 기본 화자별 전사. 짧은 모의 상담부터 녹음.
4. 상담 완료 → 화자와 시간 구간이 있는 발언 카드 확인.
5. 옆자리 화자 전체 체크 해제 또는 해당 발언 카드 체크 해제.
6. 한 화자로 섞인 경우 그 발언만 제외하거나 화자 이름을 직접 수정.
7. 시간 버튼으로 해당 원음 재생. 잘못 인식한 말·날짜·금액을 발언 칸에서 수정.
8. 아래 선택된 대화 칸에서 포함 내용 확인 → 검토 체크 → 초안 생성.
9. 같은 녹음을 비교하려면 메모리 유지 상태에서 원문 비교 모드 또는 보정 설정을 바꾸고 전사 시작. 매번 API 1회 발생.
10. 테스트 후 녹음 삭제. 최대 15분, 입력 20MB. 긴 상담은 처리 시간이 늘어납니다.

화자가 두 명이나 일곱 명으로 나왔다는 사실만으로 정확도를 판단하지 않습니다. 사람이 작성한 정답과 발언별로 비교하여 누락·오인식·다른 상담의 혼입을 각각 기록합니다. 다글로 출력도 비교 자료이며 정답지는 아닙니다.

## 4. main 반영

테스트 후 PR base main / compare test/v1.3-speakers로 생성. 변경 내용·테스트 결과 확인 후 병합합니다. 기존 Render 운영 서비스에도 DIARIZE_MODEL을 추가하고 최신 main 커밋을 배포합니다. 테스트 서비스는 필요가 끝나면 Suspend할 수 있습니다.

## 모델 지원 기간

gpt-4o-transcribe-diarize는 공식 종료 예정일 2027-02-26인 호환 모델입니다. 현재 프로젝트의 화자 구분 비교용으로 사용하며 장기 운영 전에 교체 검토가 필요합니다. 접근 오류 시 자동 모델 전환·재과금 없이 중단합니다.
