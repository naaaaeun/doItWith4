# 연금 상담 음성인식 용어집

공개 제도명과 업무 표기를 음성인식 힌트로 사용합니다. 지급액·연령·요율·지원 한도나 자격 판정 규칙은 포함하지 않습니다.

| 분야 | 항목 수 | 구분 목적 |
|---|---:|---|
| 가입·자격 | 28 | 가입종별과 자격 변동을 구분하는 용어 |
| 보험료·납부 | 29 | 고지·납부·미납·납부 재개를 다루는 용어 |
| 노령·청구 | 30 | 연금 종류와 청구·지급 관련 용어 |
| 추납·반납·크레딧 | 18 | 가입기간 보완과 일시금·크레딧 관련 용어 |
| 농어업인·보험료 지원 | 25 | 농어업 경영·경작 확인과 보험료 지원 용어 |
| 장애·유족 | 21 | 장애·사망 관련 급여와 수급권 변동 용어 |
| 계좌·접수·서류 | 37 | 수급계좌 변경과 접수·서류·방문 관련 용어 |
| 기초연금 | 15 | 기초연금 상담에서 국민연금과 혼동하지 않아야 할 용어 |

분야 간 중복을 제외한 고유 용어는 203개입니다. 실행용 목록은 glossary.json이며 glossary.txt는 조회용 목록입니다.

## 힌트 선택

화자 전사에서 실제로 나온 용어와 주제 신호를 확인하여 최대 40개를 선택합니다. 농사·경작·경영체, 추납·반납, 조기노령·연기, 장애·유족, 기초연금 등 서로 다른 상담 문맥을 구분합니다. 문맥이 부족하면 여러 분야의 기본 용어를 사용합니다. 용어를 인식 힌트로 제공하는 것이며, 들리지 않은 단어를 결과에 강제로 추가하거나 모델을 파인튜닝하는 기능은 아닙니다.

농사 맥락의 농화민→농어민, 경영차→경영체 표기 규칙과 원문 대조를 유지합니다. 새로운 유사어를 무조건 치환하지 않으며 숫자·날짜·부정 표현의 변경은 보류합니다.

## 공개 참고 자료

- 용어·가입: https://www.nps.or.kr/pnsinfo/ntpsklg/getOHAF0038M0.do
- 급여: https://www.nps.or.kr/pnsinfo/ntpsklg/getOHAF0048M0.do
- 가입·지원: https://www.nps.or.kr/pnsinfo/ntpsklg/getOHAF0021M0.do
- 노령: https://www.nps.or.kr/pnsinfo/ntpsklg/getOHAF0056M0.do
- 장애: https://www.nps.or.kr/pnsinfo/ntpsklg/getOHAF0065M0.do
- 계좌: https://www.nps.or.kr/pnsinfo/ntpsklg/getOHAF0100M0.do
- 크레딧: https://www.nps.or.kr/pnsinfo/ntpsklg/getOHAF0095M0.do
- 기초연금: https://bokjiro.go.kr/ssis-tbu/twataa/wlfareInfo/moveTWAT52011M.do?wlfareInfoId=WLF00001164
