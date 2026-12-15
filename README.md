<div align="center">

<img src="./counsel-eum-banner-v3.png" width="100%" alt="상담e음 | 상담과 기록을 잇다, 국민과의 소통을 잇다. 국민연금 민원 상담이력 작성 지원 생성형 AI">

# 상담e음 | 상담이음

국민연금 민원 상담이력 작성 지원 생성형 AI 웹 서비스

![Python](https://img.shields.io/badge/Python-201B73?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-201B73?style=for-the-badge&logo=fastapi&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI-GPT-201B73?style=for-the-badge)
![CLOVA Speech](https://img.shields.io/badge/NAVER-CLOVA%20Speech-201B73?style=for-the-badge)

[![서비스 체험](https://img.shields.io/badge/서비스_체험-4E7814?style=for-the-badge&logo=render&logoColor=white)](https://doitwith4-clova.onrender.com/)
[![시연 영상](https://img.shields.io/badge/시연_영상-C76700?style=for-the-badge&logo=youtube&logoColor=white)](https://youtu.be/9S_OCuL7B3I)

한양대학교 생성형 AI 개발 · 사랑해조💙 (4조)

[팀 소개](#팀-소개) · [홍보 영상](#promotion) · [프로젝트 소개](#상담e음소개---상담과-기록을-잇다-국민과의-소통을-잇다-상담이음) · [서비스 시연](#%EF%B8%8F-상담e음-서비스-시연) · [홍보 및 피드백](#-홍보-및-사용자-피드백) · [테스트](#%EF%B8%8F-테스트-및-개선-기록) · [기대 효과](#-기대-효과-및-향후-개선-방향) · [구현 범위와 한계](#구현-범위와-한계)

</div>

---

## 팀 소개

**사랑해조💙 (4조)** 

<div align="center">

<table>
  <tr>
    <td align="center" width="25%"><img src="./jaeyoon_avatar.png" width="150" alt="김재윤 캐릭터"></td>
    <td align="center" width="25%"><img src="./hyeyeon_avatar.png" width="150" alt="김혜연 캐릭터"></td>
    <td align="center" width="25%"><img src="./naeun_avatar.png" width="150" alt="이나은 캐릭터"></td>
    <td align="center" width="25%"><img src="./yongmi_avatar.png" width="150" alt="이용미 캐릭터"></td>
  </tr>
  <tr>
    <td align="center"><strong>김재윤</strong></td>
    <td align="center"><strong>김혜연</strong></td>
    <td align="center"><strong>이나은</strong></td>
    <td align="center"><strong>이용미</strong></td>
  </tr>
  <tr>
    <td align="center"><a href="https://github.com/kijayu">@kijayu</a></td>
    <td align="center"><a href="https://github.com/Yonyoniya">@Yonyoniya</a></td>
    <td align="center"><a href="https://github.com/naaaaeun">@naaaaeun</a></td>
    <td align="center"><a href="https://github.com/yongmiiiiiii">@yongmiiiiiii</a></td>
  </tr>
</table>

<!-- 팀원별 담당 역할은 확인 후 추가할 수 있습니다. -->

</div>

---
---
<a name="promotion"></a>
# 상담직원의 현실적인 고민에서 시작된 상담e음 😮‍💨

<div align="center">

[<img src="https://img.youtube.com/vi/kdBMFgR0ioA/hqdefault.jpg" width="450" alt="상담e음 숏폼 홍보 영상">](https://youtube.com/shorts/kdBMFgR0ioA)

[▶ 숏폼 홍보 영상 시청하기](https://youtube.com/shorts/kdBMFgR0ioA)

</div>

---

# 상담e음소개 - “상담과 기록을 잇다, 국민과의 소통을 잇다. 상담이음”
상담직원은 민원 상담 건마다 **상담이력을 수기로 등록해야 하는 번거로움**이 존재한다.
내방민원이 집중될 경우 신속한 민원 응대 과정에서 **상담이력 등록이 누락되거나, 
고객정보 혼동으로 인해 상담내용이 잘못 등록되는 문제**가 발생할 수 있다.

이에 **AI 기반 상담이력 자동생성 서비스 「상담이음」**을 개발하여 업무 부담을 경감하고,  
**상담이력 관리의 정확성 및 업무 효율성을 높여** 고객 중심의 상담환경을 조성하고자 한다.

웹 브라우저에서 상담 음성을 녹음한 뒤 **네이버 CLOVA Speech API를 통해 음성인식 및 화자 분리**를 수행하고, **OpenAI GPT API**와 연동하여 사전에 정의한 프롬프트 규칙에 맞춰 **상담이력을 자동 생성**하는 웹 서비스입니다. 서버는 **Render**를 통해 배포·운영합니다.

## ⭐️주요 기능⭐️

* **브라우저 음성 녹음 및 전사:** 별도의 프로그램 설치 없이 웹 브라우저에서 상담 음성을 녹음하고 텍스트로 변환
* **상담 보관함:** 여러 상담을 녹음해 보관하고, 원하는 상담을 골라 분석. 상담별 전사·상담이력·선택 항목을 따로 유지하며, 페이지를 닫으면 자동 삭제
* **화자 분리 및 선택:** 대화 참여자별 화자를 구분하고, 2인 상담은 직원·민원인을 자동 구분. 주변 대화 및 불필요한 발언 제외, 화자명 직접 수정 가능
* **표기 통일:** 금액은 "000,000원" 형식으로 표기하고 "약 ~만 원" 같은 어림 금액은 그대로 유지. "다음 달 말일" 같은 날짜는 상담일 기준 날짜로 변환
* **전문용어집 적용:** 국민연금 상담 관련 전문용어를 활용한 음성인식 정확도 개선
* **개인정보 마스킹:** 개인정보 자동 마스킹 및 사용자 지정 단어 추가 마스킹
* **상담이력 자동 생성:** GPT API 및 국민연금 상담 업무에 특화된 프롬프트를 활용한 통일된 형태의 상담이력 제공
* **방문 유형 자동 판단:** 상담 내용을 기반으로 본인 내방, 대리 내방, 동반 내방 여부 판단
* **상담 유형 자동 분류:** 자격상담, 납부상담, 급여상담 등 상담 내용에 따른 세부 분류 및 해시태그 생성
* **불만 민원·중위수 가입 처리:** 불만 민원 선택 시 불만 사유를 포함하고, 중위수 기준 가입 처리 선택 시 상담이력에 해당 문구 추가
* **상담이력 검토 및 복사:** 생성된 상담이력 및 해시태그 수정·복사
* **근거 발언 확인:** 상담이력의 항목(키워드)을 누르면 해당 내용이 나온 상담 발언을 바로 확인 가능

## 서비스 체험
🔗 [상담이음 바로가기](https://doitwith4-clova.onrender.com/)

- 체험 코드 입력 후 서비스 이용 가능
- 본 서비스는 외부 AI API를 활용하므로, 개인정보 보호를 위해 가상의 상담 내용 또는 개인정보 수집·이용 및 외부 전송에 대한 동의를 받은 상담 내용만 이용해 주세요.
- 무료 서버 이용으로 최초 접속 시 로딩 시간이 소요될 수 있습니다.
 


## 시작하기

1. 체험 코드를 입력하여 로그인합니다.
2. 외부 음성인식 서비스 전송 안내를 확인합니다.
3. 마이크 권한을 허용하고 [녹음 시작]을 누릅니다.
4. 상담 종료 후 [상담 완료]를 누르면 녹음이 상담 보관함에 저장됩니다.
5. 상담 보관함에서 분석할 상담을 선택하고 [분석 시작]을 눌러 음성 전사를 진행합니다.
6. 전사 결과를 확인하고 불필요한 화자 및 발언을 제외합니다. 필요 시 전사 내용을 수정하고 개인정보를 추가 마스킹합니다.
7. 해당하는 경우 [불만 민원] 또는 [중위수 기준으로 가입 처리]를 선택합니다.
8. [상담이력 생성] 버튼을 클릭하여 상담이력 및 해시태그를 생성합니다.
9. 항목을 눌러 근거 발언과 대조하고, 필요 시 [수정하기]로 수정한 뒤 복사합니다.


---

## 🖥️ 상담e음 서비스 시연

<div align="center">

[![상담e음 시연 영상](https://img.youtube.com/vi/9S_OCuL7B3I/hqdefault.jpg)](https://youtu.be/9S_OCuL7B3I)

**이미지를 클릭하면 시연 영상으로 이동합니다.**

[서비스 체험하기](https://doitwith4-clova.onrender.com/) · [상담이력 초안 예시](./%EC%83%81%EB%8B%B4%EC%9D%B4%EC%9D%8C%20%C2%B7%20%EC%83%81%EB%8B%B4%EC%9D%B4%EB%A0%A5%20%EC%B4%88%EC%95%88.pdf)

</div>

<!-- 실제 서비스 화면을 저장소에 올린 후 아래에 이미지 링크를 추가하세요. -->

## 서비스 처리 과정

```mermaid
flowchart TD
    A[상담직원: 웹 브라우저 녹음] --> B[상담 종료 및 음성 전송]
    B --> C[CLOVA Speech: 음성인식 및 화자 분리]
    C --> D[전사 결과 마스킹]
    D --> E[직원: 화자 선택 및 전사 검토]
    E --> F[마스킹된 텍스트 및 업무 특화 프롬프트]
    F --> G[OpenAI GPT: 상담이력 초안 생성]
    G --> H[직원: 최종 검토 및 수정]
    H --> I[상담이력 복사]
    classDef staff fill:#EDEDF8,stroke:#201B73,color:#201B73,stroke-width:2px;
    classDef process fill:#F1F8DD,stroke:#82AA27,color:#284500,stroke-width:1.5px;
    classDef ai fill:#FFF1DF,stroke:#F08300,color:#713B00,stroke-width:2px;
    class A,E,H,I staff;
    class B,D,F process;
    class C,G ai;
```

AI는 상담이력 작성을 보조하며, 최종 기록의 확인과 활용은 상담직원이 담당합니다.

## 개발 과정 및 프로젝트 기록

| 날짜 (2026년) | 진행 내용 | 관련 자료 |
| --- | --- | --- |
| 11.06 | 프로젝트 회의 | [회의록](./1106%20%ED%9A%8C%EC%9D%98%EB%A1%9D%20%28Zoom%29) |
| 11.09 | 프로젝트 회의 | [회의록](./1109%20%ED%9A%8C%EC%9D%98%EB%A1%9D%28zoom%29) |
| 11.12 | 1차 데이터 수집 | [수집 기록](./1112%201%EC%B0%A8%20%EB%8D%B0%EC%9D%B4%ED%84%B0%20%EC%88%98%EC%A7%91) |
| 11.16 | 음성인식 테스트 | [테스트 기록](./1116%20%EC%9D%8C%EC%84%B1%EC%9D%B8%EC%8B%9D%20%ED%85%8C%EC%8A%A4%ED%8A%B8.md) |
| 11.18~19 | 2·3차 데이터 추가 | [2차](./1118%202%EC%B0%A8%20%EB%8D%B0%EC%9D%B4%ED%84%B0%20%EC%B6%94%EA%B0%80) · [3차](./1119%203%EC%B0%A8%20%EB%8D%B0%EC%9D%B4%ED%84%B0%20%EC%B6%94%EA%B0%80) · [회의록](./1119%20%ED%9A%8C%EC%9D%98%EB%A1%9D) |
| 11.21 | 초기 개발 및 오류 점검 | [개발 기록](./1121_%EC%9B%B9%EC%84%9C%EB%B9%84%EC%8A%A4_%EC%B4%88%EA%B8%B0%EA%B0%9C%EB%B0%9C_%EB%B0%8F_%EC%98%A4%EB%A5%98%EC%88%98%EC%A0%95.md) |
| 11.30 | v1.1 개발 및 웹 배포 테스트 | [개발 기록](./1130%20v1.1%20%EA%B0%9C%EB%B0%9C%20%ED%98%84%ED%99%A9) |
| 12.02 | v1.4 진행 공유 및 분류·보안 개선 논의 | [회의록](./1202_%ED%9A%8C%EC%9D%98%EB%A1%9D.md) |
| 12.06 | 프로젝트 회의 | [회의 기록](./1206%20%ED%9A%8C%EC%9D%98) |
| 12.14 | v1.7.0 최종 버전 및 배포 서비스 테스트 | [v1.7.0 검사 보고서](./final/TEST_REPORT.md) |

## 📋 홍보 및 사용자 피드백

서비스의 개발 취지와 사용 방법을 알리기 위해 홍보 콘텐츠를 제작하고, Google Forms를 활용하여 사용자 의견을 수집했습니다.

서비스 이용 과정에서 발생하는 불편 사항과 추가 기능에 대한 요구를 파악하고, 향후 서비스 개선에 필요한 사용자 피드백을 수집하기 위해 설문조사를 실시했습니다.

| 구분 | 내용 |
| --- | --- |
| 숏폼 콘텐츠 | 상담직원의 상담이력 작성 어려움을 소재로 한 공감형 홍보 영상 제작 |
| 시연 영상 | 실제 서비스 사용 과정과 상담이력 생성 결과 소개 |
| 설문조사 | Google Forms를 활용한 사용자 의견 및 개선사항 수집 |
| 마스코트 제작 | 상담e음을 친근하게 소개하고 사용자의 관심을 유도하기 위한 자체 마스코트 [이음이](https://github.com/user-attachments/assets/1b6e18b4-1a7b-4f90-9fea-27cf3d1cad2a) 제작 |

📂 [홍보 자료 모아보기](./Promo) · 📱 [숏폼 홍보 영상](https://youtube.com/shorts/kdBMFgR0ioA) · 🎬 [시연 영상](https://youtu.be/9S_OCuL7B3I) · 📝 [사용자 설문조사](https://docs.google.com/forms/d/10_-XtTuWJMy5IV9gcXb3j6vdkEADxBupwzMMN4eYQsY/viewform)

<!-- 실제 취합한 사용자 피드백과 확인된 반영 결과가 있다면 여기에 추가하세요. -->

## 🛠️ 테스트 및 개선 기록

초기 구현부터 최종 버전까지 테스트로 문제를 찾고 개선하는 과정을 반복했습니다. 설문조사로 받은 사용자 의견도 함께 반영했습니다.

| 버전 | 발견한 문제 | 개선 내용 | 관련 자료 |
| --- | --- | --- | --- |
| v1.0 (11.21) | 초기 구현 점검 (자동 테스트 7건, JavaScript 구문 검사) | 음원 처리, 전사 응답 형식, 화자 선택, 개인정보 마스킹 점검 | [초기 테스트 보고서](./TEST_REPORT.md) · [문제 및 미검증 범위](./KNOWN_ISSUES.md) |
| v1.1 (11.30) | 웹 배포 환경 점검 | 데모와 실제 분석 구분, 배포 테스트 | [개발 및 개선 기록](./1130%20v1.1%20%EA%B0%9C%EB%B0%9C%20%ED%98%84%ED%99%A9) |
| v1.2 | 전문용어·숫자·날짜의 전사 오류와 작은 녹음 음량 | 받아쓰기 전용 전사 API로 변경. 마이크 선택·입력 음량 표시·음성 보정 옵션을 추가하고, 숫자·날짜·부정 표현을 따로 확인할 수 있도록 개선 | [변경 기록](https://github.com/naaaaeun/doItWith4/commit/a23e7ec) |
| v1.3 | 상담에 포함할 화자와 발언을 골라 검토하기 어려움 | 화자 분리 결과를 바탕으로 화자 전체 또는 개별 발언을 선택·제외할 수 있게 개선. 화자명·전사 수정, 발언 구간 재생, 최대 15분 녹음 지원 | [변경 기록](https://github.com/naaaaeun/doItWith4/commit/4607956) |
| v1.3.1 | 모델의 인용문 표기 차이로 근거 연결이 누락되거나, 화면과 서버의 배포 버전이 어긋남 | 발언 ID로 요약과 전사 원문을 연결. 기존 전사를 발언 카드로 불러오는 기능을 추가하고, 화면·서버 빌드 불일치 시 분석 요청을 차단 | [변경 기록](https://github.com/naaaaeun/doItWith4/commit/043d41d) |
| v1.4 | 국민연금 전문용어 인식과 상담일지 편집 효율 개선 필요 | 203개 연금 상담 용어와 8개 주제별 문맥 힌트를 적용. 전사와 초안을 좌우 패널에 배치하고, 주요 상담 내용·결정·후속 조치를 `/`로 구분한 한 줄 기록으로 정리 | [변경 기록](https://github.com/naaaaeun/doItWith4/commit/f0993cc) |
| v1.5 | 상담 유형을 분류하고 불만 사유를 근거와 함께 기록할 필요 | 자격·납부·급여 상담의 16개 세부 유형을 자동 분류해 해시태그 생성. 불만 민원 선택 시 근거 발언을 바탕으로 불만 사유를 기록하고, 인증·세션·입력 제한을 강화 | [변경 기록](https://github.com/naaaaeun/doItWith4/commit/08e7ad8) |
| v1.5.1 | 장문 상담의 전사와 화자 구분 개선 필요 | NAVER CLOVA Speech 장문 전사·화자 분리를 기본 방식으로 적용. 연금 전문용어를 키워드 부스팅에 활용하고 인식 신뢰도가 낮은 발언에 확인 표시 추가 | [변경 기록](https://github.com/naaaaeun/doItWith4/commit/ece5b2f) |
| v1.5.2 | 녹음 종료부터 전사 검토·기록 복사까지의 흐름을 간소화할 필요 | 당시에는 녹음 종료 시 자동 분석을 적용하고, 모든 화자·발언을 기본 선택한 뒤 불필요한 항목만 제외하도록 개선. 근거 없는 항목의 채움 문구를 줄이고 상담이력과 해시태그를 함께 표시·복사 | [변경 기록](https://github.com/naaaaeun/doItWith4/commit/4e8187c) |
| v1.5.3 | 한 화자로 전사되면 서로 다른 화자의 발언이 섞임 | 단일 화자로 전사된 대화를 문장 단위로 나눠 화자를 재판정하고, 판정이 어려운 발언은 미분류로 유지 | [변경 기록](./final/CHANGELOG.md#v153--clova-sentence-turns-13) · [구현 커밋](https://github.com/naaaaeun/doItWith4/commit/7ca965a) |
| v1.6.01 | 자동 보정된 전문용어를 알아보기 어려움 (설문 의견) | 보정된 용어는 남색으로 표시하고, 상담이력의 주요 수치는 굵게 강조 | [설문 피드백](./Promo/feedback.md) · [변경 기록](./final/CHANGELOG.md#v1601--clova-audio-shelf-2) |
| v1.6.03 | 옆자리 대화가 섞이고, ‘화자 1·2’만으로 직원과 민원인을 구분하기 어려움 | 발언별로 주 상담 소속과 직원·민원인 역할을 판정하고, 두 역할로 확인된 발언만 기본 선택 | [설문 피드백](./Promo/feedback.md) · [변경 기록](./final/CHANGELOG.md#v1603--clova-primary-dialogue) · [구현 커밋](https://github.com/naaaaeun/doItWith4/commit/57e6c97) |
| v1.6.04~05 | 원문에 없는 연도가 추가되거나 비교 견적이 확정 조건으로 기록됨 | 핵심 사실별 근거를 확인하고, 비교 견적·납부 의사·민원인 진술을 실제 처리 결과와 구분 | [v1.6.04 구현 커밋](https://github.com/naaaaeun/doItWith4/commit/ba3a35a) · [v1.6.05 구현 커밋](https://github.com/naaaaeun/doItWith4/commit/f83a55f) |
| v1.7.0 (최종) | 같은 금액 중복 기재, 예정을 완료로 기록 | 최종 검증 단계 추가, 금액·날짜 표기 통일, 근거 발언 확인·수정 기능 | [v1.7.0 검사 보고서](./final/TEST_REPORT.md) |

### 개선 결과: 예시 상담 100건 (배포 서비스 실행)

같은 예시 상담 100건을 개선 전후 버전에 실행해 비교했습니다.

| 항목 | v1.6.08 (개선 전) | v1.7.0 (최종) |
| --- | --- | --- |
| 필수 기록 항목 (384개) | 362개 (94.3%) | 380개 (99.0%) |
| 필수 항목 전부 충족 | 83 / 100건 | 96 / 100건 |
| 중대 오류 (사실과 다른 기록) | 5건 | 0건 |

### 사용자 의견 분석
Google Forms를 통해 수집한 사용자 의견을 분석하고, 실제 서비스 이용 과정에서 발생한 불편 사항과 개선 요구를 파악, 수집된 피드백을 바탕으로 기능 수정 및 서비스 개선을 진행하였습니다.

📊 [설문조사 결과 및 사용자 피드백](./Promo/feedback.md)


## 🌱 기대 효과 및 향후 개선 방향

| 기대 효과 | 향후 개선 방향 |
| --- | --- |
| 상담이력 작성 부담 감소 | 수기 작성과 AI 보조 작성의 실제 소요시간 비교 |
| 기록 지연에 따른 내용 누락 감소 | 날짜·금액·전문용어 등 중요 항목의 정확도 검증 |
| 일관된 상담기록 작성 지원 | 다양한 상담 유형 및 소음 환경에서 추가 테스트 |
| 전국 지사 상담 환경 지원 | 지역별 사투리 인식이 가능한 음성인식 모델 도입 및 테스트 |

위 효과는 개발 목표이며, 정량적인 업무 개선 성과로 검증된 수치는 아닙니다.

---

## 구현 범위와 한계

- **실시간 자막 서비스가 아닙니다.** 상담 종료 후 녹음된 음성을 전사하고 분석하며, 브라우저 녹음은 최대 15분까지 지원합니다.
- NAVER CLOVA Speech API를 사용하여 음성인식 및 화자 분리를 수행하며, 주변 소음, 동시 발화, 발음 등에 따라 인식 정확도에 차이가 발생할 수 있습니다.
- 국민연금 상담 전문용어집을 적용하여 업무 관련 용어의 인식률 개선을 지원합니다.
- 전화번호·이메일·주민번호형·일부 하이픈 식별번호와 사용자가 입력한 단어를 규칙으로 마스킹합니다.
- 원본 음성은 **마스킹 전에 CLOVA Speech API로 전송**됩니다. 전사 결과를 마스킹한 뒤 사용자에게 표시하며, 상담이력 생성 요청 시에도 마스킹을 적용합니다.
- 음성인식과 화자 분리는 외부 AI(NAVER CLOVA Speech)를 사용해 모델 성능을 직접 개선하기 어려우며, 소음·동시 발화·발음에 따라 정확도가 달라질 수 있습니다.
- AI가 생성한 상담이력은 사용자의 최종 확인 및 수정 과정을 거쳐 활용합니다.
- 앱은 원본 음성, 전사 내용 및 상담이력을 DB나 파일로 영구 저장하지 않습니다. 새로고침하면 결과가 사라집니다.
- 접근 코드 인증 및 API 사용량 제한을 적용하여 서비스 이용을 관리합니다.

> 본 프로젝트는 대학 수업에서 개발한 시연용 프로토타입이며, 국민연금공단의 공식 서비스 또는 실제 업무 시스템과 연동된 서비스가 아닙니다. 마스킹이 모든 개인정보를 제거하는 것은 아니므로 공개 시연에는 가상의 상담 내용을 사용해 주세요.

---

## 아키텍처 및 배포

* **클라이언트:** HTML, CSS, JavaScript 기반 웹 UI
* **백엔드:** Python, FastAPI
* **서버 / 호스팅:** Render (`onrender.com`)
* **음성 녹음:** MediaRecorder API
* **음성인식 및 화자 분리:** NAVER CLOVA Speech API
* **AI 연동:** OpenAI GPT API (프롬프트 기반 상담이력 생성)
* **보안:** 접근 코드 인증, API 사용량 제한, 서버 환경변수를 통한 API 키 관리, 보안 응답 헤더 및 세션 보호



## Acknowledgments

이 프로젝트는 2026학년도 2학기 한양대학교 산업융합학부
「인간-인공지능협업제품서비스설계」 수업(담당 교수 정철현 (inbass@hanyang.ac.kr))의
팀 프로젝트 결과물입니다.

### 저작자

| 이름 | 소속 학과 | 이메일 |
| --- | --- | --- |
| 김재윤 | 산업융합학부 정보공학전공 | ki4ho4@hanyang.ac.kr |
| 김혜연 | 산업융합학부 정보공학전공 | hyhy0102@hanyang.ac.kr |
| 이나은 | 산업융합학부 정보공학전공 | ny1223@hanyang.ac.kr |
| 이용미 | 산업융합학부 정보공학전공 | yongmi@hanyang.ac.kr |

### 라이선스

이 프로젝트는 [라이선스명](./LICENSE)에 따라 배포됩니다.
<div align="center">
---

### 💙 상담과 기록을 잇다, 상담e음 💙

상담과 기록을 잇다, 국민과의 소통을 잇다.

상담e음이 마음에 드셨다면 ⭐ **Star**로 응원해 주세요!

여러분의 관심과 응원이 이음이의 성장에 큰 힘이 됩니다. 🌱

[![GitHub Stars](https://img.shields.io/github/stars/naaaaeun/doItWith4?style=for-the-badge&color=F08300&logo=github&label=STAR)](https://github.com/naaaaeun/doItWith4)

**Made with 💙 by 사랑해조**

한양대학교 생성형 AI 개발 4조

[![서비스 체험](https://img.shields.io/badge/서비스_체험-201B73?style=for-the-badge)](https://doitwith4-clova.onrender.com/)
[![시연 영상](https://img.shields.io/badge/시연_영상-F08300?style=for-the-badge&logo=youtube&logoColor=white)](https://youtu.be/9S_OCuL7B3I)
[![MIT License](https://img.shields.io/badge/License-MIT-82AA27?style=for-the-badge)](./LICENSE)

</div>



