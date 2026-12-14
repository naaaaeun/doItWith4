# Render 배포 — v1.1

이 패키지로 개인 PC 실행과 Render 배포를 모두 할 수 있습니다. 실제 Render 계정에 배포한 상태는 아니며, 생성된 사이트에서 파일 변환과 API 사용을 확인해야 합니다.

## 1. GitHub 업로드

ZIP을 풀고 app.py, access.py, requirements.txt, static, tests, render.yaml 등이 있는 **폴더 안의 파일·폴더 전체**를 저장소에 올립니다. .venv와 .data, 실제 음원과 키는 올리지 마세요. 기존 회의록을 지우지 마세요.

기존 최상위 README를 유지하려면 이 앱을 하위 폴더에 두어도 됩니다. 이때 수동 배포의 Root Directory는 그 하위 폴더 경로입니다. 아래 자동 설정은 render.yaml과 app.py를 저장소 최상위에 함께 둔 경우를 기준으로 합니다.

## 2-A. 수동 배포: New → Web Service

- GitHub 연결 및 저장소 선택
- Language: Python 3
- Root Directory: app.py가 저장소 최상위면 비워 둡니다.
- Build Command: `pip install -r requirements.txt`
- Start Command: `uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1 --limit-concurrency 8 --no-access-log`
- Instance Type: Free
- Health Check Path: `/healthz`

Environment에 다음을 입력합니다.

| 이름 | 값 |
| --- | --- |
| PUBLIC_DEPLOYMENT | `1` |
| OPENAI_API_KEY | 본인의 전체 API 키 |
| DEVELOPER_ACCESS_CODES | 개발자 코드 JSON, 없으면 `{}` |
| SESSION_SECRET | 임의의 긴 비밀 문자열. 최소 32자 |
| TEST_ACCESS_CODES | `{"tester1":"본인이만든12자이상체험코드"}` 형태의 JSON |
| DAILY_API_LIMIT | `50` |
| USER_DAILY_API_LIMIT | `8` |
| USER_MINUTE_API_LIMIT | `2` |
| PYTHON_VERSION | `3.12.8` |

위 체험 코드 예시는 실제 비밀번호로 사용하지 마세요. 로컬에서 `python make_codes.py`를 실행하면 무작위 체험 코드 3개와 SESSION_SECRET을 생성할 수 있습니다. **출력 결과는 GitHub에 올리지 말고 Render 설정에만 입력합니다.** 체험자에게는 해당 사람의 코드 값 하나만 전달합니다. 코드가 같으면 사용량도 공유됩니다.

Render에서 실행하는데 코드나 SESSION_SECRET을 빠뜨리면 서버는 시작을 중단합니다. 비밀번호 없는 유료 API를 실수로 공개하지 않기 위한 동작입니다.

## 2-B. 자동 설정: New → Blueprint

render.yaml을 읽게 하여 배포 설정을 자동으로 채울 수 있습니다.

- 서비스를 새로 만들 때만 사용합니다. 기존 Web Service가 있으면 중복 서버를 만들지 말고 2-A의 설정을 기존 서비스에 적용하세요.
- OPENAI_API_KEY와 TEST_ACCESS_CODES, DEVELOPER_ACCESS_CODES를 입력합니다. 개발자 코드가 필요 없으면 `{}`를 입력합니다.
- SESSION_SECRET은 자동 생성됩니다.
- compute plan이 Free인지 확인한 뒤 배포합니다.

수동 방식과 Blueprint 방식 중 하나만 선택합니다.

## 3. 배포 후 테스트

1. 사이트에서 데모를 선택하여 가상 예시가 표시되는지 확인합니다.
2. 실제 분석으로 변경하고 체험 코드로 로그인합니다.
3. 가상 상담 음원 중 30초 정도의 짧은 파일을 선택합니다.
4. 외부 전송에 동의하고 전사합니다.
5. JSON 문구가 아닌 실제 줄바꿈으로 전사가 표시되는지, 화자를 선택할 수 있는지 확인합니다.
6. 개인정보와 대화를 검토하고 초안을 생성합니다.
7. 근거 문장, 번호표·금액·날짜, 안내와 완료의 차이를 확인합니다.
8. 삭제와 로그아웃 후 화면 데이터가 남지 않는지 확인합니다.

실제 전사와 요약은 본인의 OpenAI 프로젝트 비용으로 사용됩니다. 데모는 유료 API를 호출하지 않습니다.

## 4. 체험 제한의 의미

- 음원은 최대 15분·20MB, 한 번에 1건의 AI 작업을 처리합니다.
- 일반 체험 전체 기본 하루 50회, 체험 코드별 하루 8회, 코드별 분당 2회 API 요청입니다.
- 전사 1번과 요약 1번은 합계 2회입니다. 로그인이나 데모는 이 한도를 사용하지 않습니다.
- API 전송 직전에 횟수를 차감합니다. 제공사 오류가 나더라도 반환하지 않습니다. 자동 재시도하지 않습니다.
- 날짜는 UTC 기준이며 한국 시간 오전 9시에 날짜가 바뀝니다.
- 재로그인·브라우저 변경만으로 같은 체험 코드의 카운터가 초기화되지 않습니다.
- 기본 SQLite 카운터에는 날짜·사용자 해시·횟수만 저장합니다. 음성이나 전사·초안·실제 IP는 저장하지 않습니다.
- **무료 Render의 파일시스템은 재배포·절전·재시작으로 초기화될 수 있습니다. 카운터도 사라질 수 있어 영구적인 하루 한도나 금액 상한을 보장하지 않습니다.** 지속적인 예산 통제가 필요하면 외부 영속 저장소를 연결하는 후속 작업이 필요합니다.
- 코드만 공개하고 서버를 중지하려면 Render에서 서비스를 Suspend합니다. 비용은 요청 횟수·음원 길이·토큰 사용량에 따라 달라집니다.

## 5. 다음 버전으로 업데이트

별도 서버를 또 만들지 않고 연결한 GitHub 브랜치의 파일을 수정한 뒤 같은 서비스에서 재배포합니다. Render Auto-Deploy가 켜져 있으면 커밋 후 자동 반영됩니다. 접속 주소는 같은 서비스를 유지하는 한 그대로 사용합니다.

## 공식 참고

- https://render.com/docs/deploy-fastapi
- https://render.com/docs/blueprint-spec
- https://render.com/docs/free

호스팅 요금과 무료 한도는 Render 공식 문서 및 계정 Billing 화면에서 확인하세요. 이 앱은 Render 과금 한도를 제어하지 않습니다.

## 개발자 코드

DEVELOPER_ACCESS_CODES에 등록한 코드는 실제 API 호출의 코드별 일일·분당 및 일반 체험 전체 일일 한도를 면제받으며, 일반 체험 50회도 차감하지 않습니다. 음원 15분·20MB, 한 번에 1건 처리, 로그인 시도 제한은 동일합니다. 무제한은 무료가 아니며 API 사용료는 발생합니다. 생성·추가·회수는 ACCESS_CODES.md를 참고하세요.
