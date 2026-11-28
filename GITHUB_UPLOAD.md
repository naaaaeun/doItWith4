# GitHub에 v1.0 올리기

1. 이 ZIP을 다운로드하고 **모두 압축 풀기**를 실행합니다.
2. 압축을 푼 폴더에서 README.md, app.py, requirements.txt, START.bat, static, tests가 보이는지 확인합니다.
3. 팀 저장소의 Code 화면에서 **Add file → Upload files**를 선택합니다.
4. 압축을 푼 폴더 **안의 파일과 하위 폴더를 모두** 업로드 영역에 끌어 놓습니다. ZIP 자체는 업로드하지 않습니다.
5. 업로드 목록에서 app.py, README.md, static/app.js, tests/test_app.py가 보이는지 확인합니다. .gitignore와 .env.example도 포함되어야 합니다.
6. 커밋 제목 예시: `feat: 상담이력 초안 생성 웹 서비스 v1.0 추가`
7. **Commit changes**로 저장합니다. 팀에서 작업 브랜치와 PR 방식을 정했다면 그 규칙을 따릅니다.
8. 저장소 첫 화면에 README 설명이 나타나는지 확인합니다.

## 기존 회의록과 함께 보관할 때

기존 회의록 파일과 폴더는 그대로 두고 새 앱 파일들을 추가합니다. 같은 이름의 파일이 이미 있다면 변경 내용을 확인한 뒤 교체하세요. 최상위 README가 이미 팀 소개 문서라면 앱을 `app-v1.0/` 같은 하위 폴더에 통째로 올리고, 최상위 README에 `[v1.0 실행 안내](app-v1.0/README.md)` 링크를 추가해도 됩니다. 하위 폴더에 두었으면 START.bat는 그 폴더 안에서 실행합니다.

## 업로드하지 않을 파일

- 실제 API 키, .env, .venv, __pycache__
- 실제 상담 음원, 고객 정보가 있는 전사·상담이력, 회사 내부 문서

웹의 Upload files로 올릴 때는 .gitignore가 민감한 파일 업로드를 자동으로 막아 준다고 생각하지 말고, 목록을 직접 확인하세요. 이 배포 ZIP에는 위 민감 파일이 들어 있지 않습니다.
