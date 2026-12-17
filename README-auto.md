# SUTO v4.0 개발 브랜치 (v3.4 기반)

현재 상태: 통합 수집 기반 구현 / 전체 회귀·Mac 실환경 검증 전. Draft PR #1. main 미병합.

## 사용 흐름
1. 기본 오늘~모레(3일), 또는 시작일·종료일 선택.
2. 공개 이벤트 목록/상세의 저장 HTML 및 MIA DOM JSON 선택. HTML의 상대 마감일은 입력한 캡처일 기준, JSON은 자체 캡처일 기준.
3. 슈퍼투데이 기존 Chrome 방식과 이벤트코리아 공개 GET 방식은 각각 운영자의 자동 수집 허용을 확인했을 때만 선택. 두 옵션은 기본 OFF. 이벤트코리아는 robots.txt 확인 실패/불허 또는 403/429/리다이렉트 시 해당 소스 중단. 이벤트하우스와 티핑코리아는 현재 저장 자료 가져오기만 지원. 로그인이 필요한 경유 버튼은 자동 실행하지 않음.
4. XLSX를 Google Sheets로 가져오기. 날짜별 탭만 기본 출력, 정적 전체 탭은 선택. G:L 응모 기록은 Sheets에서 관리.
5. 중지/장애 시 이미 확보된 결과 보존. 출력 폴더의 .suto-checkpoints/*.sqlite3로 저장 자료 복구 및 추가 가능. 복구는 기존 관측치 재사용이며 중단된 실시간 요청 자동 재개가 아님.

## 출력
- XLSX: 수합 현황 및 날짜별 탭, 12열(마감일, 응모처, 형태, 이벤트명, 경품, 응모 링크, 다츠 제출, 다츠, 뮤즈 제출, 뮤즈, 기타1, 기타2).
- TXT: 12열 TSV, UTF-8 BOM.
- LOG: 수집 진단. 실패/미시도/중지 0건은 LOG만 생성. 명시적 정상 빈 목록일 때만 헤더 전용 데이터 파일 가능.
- F 셀 메모: 원본 후보·인증 주소·출처·마감 시각·검증 근거. B 등급은 공고에서 주소 추출, 목적지 직접 검증 아님. 원본 주소가 확실히 하나로 선택되지 않으면 기존 상세 주소 보존. Google Sheets 변환 시 메모 보존 여부 별도 검증 필요.
- 주최사/핵심 제목/마감일 기준 보수적 병합. 모호한 건 삭제하지 않음. 숫자 ID는 기존 수집 내부에만 유지.
- 이전 배치의 Sheets 원장을 자동 덮어쓰지 않음. 동일 기간 재수집 비교는 아래 선택 명령으로 JSON 검토 계획을 작성(실제 Sheets 쓰기 없음).

## 검증 및 Mac 설치
개발 브랜치에서 테스트 실행 결과를 확인한 후 설치. 아직 안정판이 아님.
```sh
python3 -m pip install beautifulsoup4 openpyxl playwright
python3 -m playwright install chromium
python3 -m unittest discover -v
```
기존 Mac 바탕화면 앱 설치 스크립트는 신규 모듈도 포함. 실행 중인 기존 앱을 종료하고 설치.

## CLI (선택)
```sh
python3 auto_deadline.py --start 2026-12-18 --end 2026-12-20 --captured-on 2026-12-17 --import list.html --import detail.json
python3 auto_deadline.py --start 2026-12-18 --end 2026-12-20 --resume '/path/to/batch.sqlite3'
python3 sheet_plan.py existing-sheet.xlsx new-batch.xlsx --out update-plan.json
```
동일 기간 갱신 계획은 날짜별 탭의 12열 헤더와 A:F 현재 값을 대조. 기존 기록 G:L 자동 수정 금지, 기존 행 자동 삭제/재정렬 금지. 신규 날짜 탭 및 모호한 매칭은 검토 대상으로 남김. 실제 Sheets API 연동 및 원격 응모 원문 열람 검증은 아직 미구현.

자동 수집 허용을 별도로 확인한 경우에만 CLI 옵션 --allow-suto-live 또는 --allow-eventskr-live 사용. 실사이트에서 장시간 수집/허용 여부를 테스트한 것으로 해석하지 말 것. 
