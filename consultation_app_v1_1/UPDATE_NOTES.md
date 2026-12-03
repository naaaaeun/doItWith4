# 상담이음 v1.5.2 — CLOVA Speech 비교 테스트

## 구성

기본 음성인식 제공사는 CLOVA Speech입니다. 마이크 녹음 종료 후 메모리에서 변환한 WAV를 장문 인식 API에 한 번 전송하여 음성인식과 화자 분리를 수행합니다. 공동 연금 용어집의 203개 고유 용어 중 지원 대상 단어를 키워드 부스팅에 전달합니다. 화자 수는 자동 추정하며 시간 정보는 밀리초에서 초로 변환합니다. 신뢰도 0.75 미만은 원음 확인 대상으로 표시하는 앱 자체 기준입니다. 이는 실제 정확도 측정값이 아닙니다.

기존 화자 및 발언 선택·수정, 개인정보 마스킹, 불만 민원, 상담이력과 16개 세부 분류 해시태그 생성은 유지합니다. GPT API에는 검토 후 선택한 전사가 전달됩니다.

## v1.5.2 화면 및 상담이력 개선

- 녹음 전에 외부 API 전송에 동의하면 상담 완료 시 자동으로 분석합니다. 실패 시에만 분석 재시도 버튼을 표시합니다.
- 전사 직후 모든 화자와 발언을 선택합니다. 옆자리 대화는 체크 해제하여 제외합니다.
- 근거 없는 문의 유형·일정·불만 사유 등과 단순 확인 필요·언급 없음 표기를 상담이력에서 생략합니다. 실제 안내한 확인 업무·취소·부정 표현은 유지합니다.
- 상담이력 아래 한 줄에 해시태그를 표시하고 함께 복사합니다. 근거 및 제외 영역에서 태그를 해제하면 본문도 갱신합니다.

## 네이버 클라우드 설정

1. [네이버 클라우드 CLOVA Speech](https://www.ncloud.com/product/aiService/clovaSpeech)에 접속하고 계정을 준비합니다.
2. 콘솔에서 Object Storage 버킷을 준비합니다. 장문 인식 도메인 생성에 필요한 설정이며, 앱은 음원과 결과를 Object Storage에 올리는 기능을 사용하지 않습니다.
3. AI Services → CLOVA Speech → Domain → 도메인 생성에서 장문 인식 및 Free 플랜을 선택합니다. Free 도메인은 계정당 1개이며 삭제할 수 없습니다.
4. 생성된 도메인의 빌더 → 설정 → 연동 정보에서 Secret Key를 생성하고 Invoke URL 및 Secret Key를 복사합니다. URL은 콘솔에 표시된 기본 Invoke URL 전체를 사용합니다. 코드에서 /recognizer/upload를 붙입니다.
5. 실제 Secret Key 및 Invoke URL은 서버 환경변수에만 등록합니다. GitHub에 게시하지 않습니다.

Free 플랜은 공식 상품 안내상 월 20분이며 과금 시간은 15초 단위로 올림됩니다. Object Storage 등 부가 서비스 요금과 실제 콘솔의 이용 한도를 별도로 확인합니다.

- [도메인 생성 가이드](https://guide.ncloud-docs.com/clovaspeech-domain)
- [장문 빌더 연동 정보](https://guide.ncloud-docs.com/docs/clovaspeech-builder-long)
- [장문 인식 API](https://api.ncloud-docs.com/docs/ko/ai-application-service-clovaspeech-longsentence-local)

## 기존 Render 사이트 적용

기존 GitHub 테스트 브랜치의 app.py가 있는 폴더에 ZIP 안 consultation_app_v1_1 내용물을 교체합니다. 기존 README.md는 그대로 사용합니다. Root Directory와 기존 서버 환경변수를 유지합니다.

Render → 기존 Web Service → Environment에서 아래 세 변수를 추가합니다.

| Key | Value |
|---|---|
| ASR_PROVIDER | clova |
| CLOVA_INVOKE_URL | 도메인의 Invoke URL |
| CLOVA_SECRET_KEY | 도메인의 Secret Key |

기존 OPENAI_API_KEY는 요약과 해시태그 생성에 필요합니다. 기존 접근 코드와 SESSION_SECRET 등은 유지합니다. 최신 커밋을 배포하고 /healthz를 확인합니다.

```json
{"status":"ok","version":"1.5.1","build":"clova-workflow-2","assets_ready":true}
```

페이지 상단과 녹음 영역에서 CLOVA Speech가 표시되는지 확인합니다. 개인 PC에서는 기존 START.bat 실행 후 OpenAI 키와 CLOVA 연동 정보를 입력합니다.

## 비교 테스트 방법

같은 음원 조건으로 먼저 CLOVA를 사용하고 나중에 Render의 ASR_PROVIDER를 openai로 변경하여 동일한 기존 OpenAI 이중 전사를 실행합니다. 비교 중에는 제공사 이름을 화면에서 확인합니다. 설정 오류나 호출 실패 때 다른 제공사로 자동 재요청하지 않습니다.

CLOVA 분석 1회와 GPT 요약 1회는 체험 한도 2회를 사용합니다. OpenAI 비교 방식은 분석 2회와 GPT 요약 1회를 사용합니다. 실사용 요금은 요청 건수 외에 제공사별 음성 길이, 화자 기능, 토큰 사용량 등에 따라 달라집니다.

## 검증 범위

모의 API·실제 음원 컨테이너 변환·모의 화면 흐름으로 검증합니다. 실제 계정과 키를 등록한 호출 및 기존 상담 음원의 정확도 비교는 배포 후 수행합니다. 자세한 테스트 결과는 QUALITY_REVIEW.md를 참고합니다.
