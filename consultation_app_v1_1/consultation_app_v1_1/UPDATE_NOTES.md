# 상담이음 v1.5 적용 안내

빌드: `hashtags-security-2` / Python 3.12 기준.

## 적용한 기능

상담분류를 미리 고르는 선택란은 없습니다. 공통 연금 용어집에서 대화 문맥에 맞는 힌트를 사용해 녹음을 전사합니다. 주 상담의 화자·발언을 선택하고 개인정보를 검토한 뒤 상담이력을 생성하면, 같은 요청에서 상담 내용을 분류하여 해시태그 탭에 표시합니다. 분류 전용 추가 API 호출은 없습니다. 생성 토큰 수에 따라 실제 요금은 달라질 수 있습니다.

| 대분류 | 세부 분류 |
|---|---|
| 자격상담 | 사업장, 사업장가입자, 지역가입자, 외국인가입자, 임의(계속)가입자, 실업크레딧, 가입내역안내 |
| 납부상담 | 사업장 납부, 지역/임의납부, 반납금/추납보험료 |
| 급여상담 | 노령연금, 장애연금, 유족연금, 반환(사망)일시금, 사후관리, 환수금 및 구상금 |

한 상담에 여러 주제를 포함할 수 있습니다. 등록된 세부 분류의 근거가 부족하면 태그를 억지로 만들지 않습니다. 예를 들어 `지역/임의납부`로 분류된 경우 `#납부상담 #지역임의납부`로 복사됩니다. 원래 분류명은 코드와 화면의 접근성 이름에 유지하고, 해시태그의 공백·괄호·슬래시만 제거합니다.

해시태그 카드를 펼치면 근거 발언을 볼 수 있으며 체크 해제한 태그는 복사에서 제외됩니다. 모든 하위 태그를 해제한 대분류도 복사에서 빠집니다. 대화를 수정하거나 새 상담을 시작하면 이전 해시태그는 지워집니다. AI의 분류가 맞는지는 직원이 최종 검토합니다.

녹음 버튼 아래 “불만 민원”을 체크하면 근거 발언이 있는 경우 한 줄 상담이력 끝에 `불만 사유: …`를 추가합니다. 체크 자체나 말투로 원인을 추정하지 않습니다. 사유 발언이 없으면 해당 사유 확인 필요 표시를 사용합니다.

## GitHub·Render 교체

1. ZIP 안 `consultation_app_v1_1`은 기존 배포 경로를 유지하기 위한 폴더명입니다. 실행 버전은 v1.5입니다.
2. 기존 테스트 브랜치에서 app.py가 있는 폴더에 압축 폴더 **안의 내용물 전체**를 교체합니다. 같은 이름의 폴더를 한 겹 더 넣지 않습니다.
3. README.md는 ZIP에 없습니다. 저장소에 직접 작성한 README를 그대로 유지합니다.
4. 기존 classification.py·classification.json이 저장소에 남아 있다면 삭제해도 됩니다. 이번 앱은 해당 파일을 읽지 않습니다.
5. Render의 기존 브랜치·Root Directory·환경변수를 유지한 채 최신 커밋을 배포합니다. 새 사이트나 새 API 키를 만들 필요는 없습니다. 세션 검증 방식이 바뀌었으므로 업데이트 뒤에는 다시 로그인합니다.
6. Build Command: `pip install -r requirements.txt`
7. Start Command: `uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1 --limit-concurrency 8 --no-access-log`
8. Health Check Path: `/healthz`

정상 확인값:

```json
{"status":"ok","version":"1.5","build":"hashtags-security-2","assets_ready":true}
```

서버는 v1.5이지만 build가 classification-complaint-1이면 이전 파일입니다. 화면과 서버 파일이 일치하지 않으면 분석 요청을 차단합니다. static 폴더도 함께 교체하고 새로고침합니다.

## 실행·운영 설정

개인 PC는 Python 3.12에서 START.bat를 실행합니다. 최초 의존성 설치 후 API 키를 숨김 입력하거나 환경변수로 설정합니다. 브라우저 사용자는 프로그램 설치 없이 배포 주소에 접속합니다. 마이크는 HTTPS 또는 localhost에서 사용합니다.

기존 설정을 유지합니다: PUBLIC_DEPLOYMENT=1, OPENAI_API_KEY, TEST_ACCESS_CODES, DEVELOPER_ACCESS_CODES, SESSION_SECRET(32자 이상), DAILY_API_LIMIT=50, USER_DAILY_API_LIMIT=8, USER_MINUTE_API_LIMIT=3. 기본 모델은 DIARIZE_MODEL=gpt-4o-transcribe-diarize, TRANSCRIBE_MODEL=gpt-transcribe, SUMMARY_MODEL=gpt-4o-mini입니다. 실제 접근 코드는 JSON의 값마다 12~256자이고 서로 달라야 합니다. .env.example은 참고 파일이며 자동으로 읽지 않습니다.

최대 녹음은 15분·20MB이며 마이크 녹음만 제공합니다. 음성 분석 API 2회, 상담이력·해시태그 동시 생성 1회입니다. 일반 체험의 일일 한도는 한국시간 자정에 구분합니다. 실패한 요청도 예약 횟수는 반환하지 않습니다. 개발자 코드는 체험 횟수 제한만 제외되며 API 비용과 서버 동시 처리 제한은 적용됩니다.

공개 배포의 SQLite 사용량·로그아웃 무효화 정보는 USAGE_DB_PATH에 저장됩니다. 이 경로가 임시 디스크이면 재배포·재시작 때 사라질 수 있습니다. 운영용 지속 저장소를 연결하기 전에는 비용 상한이나 재시작을 넘는 세션 취소를 보장하지 않습니다.

## 검증 도구

기능·보안 테스트는 `python -m unittest discover -s tests -q`로 실행합니다. 개발 검증 도구까지 사용하려면 Node.js와 `pip install -r requirements-dev.txt` 설치 후 `python verify.py`를 실행합니다. `python verify.py --audit`는 의존성 취약점 조회도 수행합니다. 일반 사이트 사용자에게 이 도구 설치는 필요하지 않습니다.

완성도 검토는 QUALITY_REVIEW.md, 보안 분석과 적용 범위는 SECURITY_REVIEW.md를 참고합니다. 실제 키·코드·상담 음원·전사는 패키지에 포함하지 않습니다.
