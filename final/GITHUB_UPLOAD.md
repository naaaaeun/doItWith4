# GitHub에 올리기

1. 이 ZIP을 풀고 app.py, access.py, requirements.txt, render.yaml이 보이는 폴더를 엽니다.
2. 팀 GitHub 저장소에서 Add file → Upload files를 선택합니다.
3. 위 폴더 **안의 내용물 전체**를 끌어 놓습니다. ZIP 자체를 올리는 방식은 코드 배포가 아닙니다.
4. 기존 회의록과 문서는 보존합니다. 이름이 같은 README가 이미 있다면 앱을 하위 폴더에 넣는 방식도 가능합니다.
5. 커밋 메시지 예시: `feat: 상담이음 v1.1 통합 검토본 추가`
6. Render 설정은 RENDER_DEPLOY.md를 따릅니다.

## 배치 방식

- 저장소 최상위에 app.py를 두었다면 Render Root Directory를 비워 둡니다. render.yaml Blueprint도 이 구조를 기준으로 작성했습니다.
- 하위 폴더에 app.py를 두었다면 수동 Web Service 설정의 Root Directory를 그 폴더 경로로 지정합니다. 이때 Blueprint를 쓴다면 rootDir 등 경로 설정도 조정해야 합니다.

## 제외할 파일

API 키, 생성한 실제 체험 코드, SESSION_SECRET, .env, .venv, .data, 고객 음원·전사·초안은 업로드하지 마세요. .gitignore는 로컬 Git용이며 웹 업로드 목록은 직접 확인해야 합니다.

make_codes.py는 비밀값을 생성하는 코드이므로 올려도 되지만, 실행한 뒤 나온 출력 결과는 공개하지 않습니다. 패키지에는 실제 키와 비밀번호가 없습니다.
