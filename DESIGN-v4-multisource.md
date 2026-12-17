# SUTO v4.0 통합 수집 설계서 (v3.4 기반)

상태: 설계/출력 스키마 1단계 개발. 신규 사이트 라이브 수집은 미검증·미연결.
기준: 238029350244c5a5588eb0ed343fcfa060205eb0 (v3.4).
목표: 기존 슈퍼투데이 수집을 유지하면서 이벤트하우스, 이벤트코리아, 티핑코리아를 보완 수집하고 동일 이벤트를 병합한다. 실제 참여 주소가 확보되면 F열을 교체한다. 원본 확인 실패 시 기존 상세 주소를 보존하며 실패를 마감으로 간주하지 않는다.

## 1. 현재 실행 경로 및 보존 대상

- auto_deadline.py: source_url, parse_page, collect, save. 목록 날짜/페이지/ID 검증 및 수집 실패 감지 유지.
- browser_fetch.py: Chrome의 정상 목록 로딩, 키워드 팝업 나중에/X 처리, 접근 제한 감지 유지.
- range_runner.py: run_range, GuiPacer. 날짜 범위, 중지, 부분 저장, 진행 알림 유지.
- suto_gui.py: 날짜 선택, 기본 20초 간격(+/- 5초), 큐 기반 워커 및 UI 업데이트 유지.
- 바탕화면앱설치.command: 리소스 복사 방식 유지; 후속 구현에서 신규 모듈과 버전 메타데이터를 명시적으로 추가한다.
- 기존 v3.4 17필드 수집 레코드는 1단계에서 유지하고 export_row에서만 12열로 투영한다. 레거시 deadline.py/suto.html은 별도 도구이므로 이 단계 변경 대상이 아니다.

## 2. 사용자 출력 계약 (이번 브랜치에 구현)

A 마감일 / B 응모처 / C 형태 / D 이벤트명 / E 경품 / F 응모 링크 / G 다츠 제출 / H 다츠 / I 뮤즈 제출 / J 뮤즈 / K 기타1 / L 기타2.

전체/날짜별 Excel 및 TXT 동일. 발표일, 당첨자 수, 이벤트 ID, 버드 제출/버드는 출력하지 않는다. 기존 내부 ID는 페이지 검증·중복 제거에 계속 사용한다. 기타1/기타2는 자유 입력이며 상태/답변 강제 규칙을 두지 않는다. 빈 기록 열은 비워 둔다.

Excel: 데이터 행 15.75pt(96dpi에서 21px 상당), wrap_text=False, 세로 가운데, 첫 행 고정, 기본 필터 없음. F는 실제 하이퍼링크, URL 텍스트 보존. Google Sheets 변환 시 표시/행 높이 해석은 별도 확인. 긴 셀은 옆에 값이 있으면 잘릴 수 있으며 원문은 보존된다. 기존 작업 중인 구글 시트는 자동으로 덮어쓰지 않는다.

## 3. 수집 어댑터 계약 (후속 구현)

공통 EventRecord: source, source_id, source_detail_url, organizer, title, platform, kind, prize, deadline_date, deadline_time(optional), body_text, body_html(optional), candidates, primary_url, link_grade, link_reason, evidence, source_refs. 원본 식별자와 근거는 내부 데이터 또는 F 셀 메모로 보존; 출력 열은 추가하지 않는다.

소스별 결과 SourceReport: source, target_dates, pages_seen, explicit_last/next, collected, skipped, duplicates, failed, coverage, reason. 명시적 마지막 페이지/종료 조건 검증이 없으면 complete로 표시하지 않는다. 날짜는 KST 실행 시작일 기준으로 D-n을 해석한 후 상세 기간의 종료일과 대조. 게시일/시작일/발표일을 마감일로 오인하지 않는다. 날짜 범위 밖의 건과 기간 미확인 건은 자동으로 날짜별 시트에 넣지 않는다. 12월→1월은 실제 날짜 범위로 해석. 광고/세미나/유료 등 경품 이벤트가 아닌 행은 규칙과 증거를 남겨 제외.

### 3.1 SuperToday (기존)
v3.4 collect 그대로 사용. 수집 실패 후 해당 소스 추가 요청 중단 규칙 그대로. BrowserFetcher가 실패하더라도 독립 소스는 계속 처리(사용자 중지/한국 날짜 변경은 전체 중단). 기존 상세 URL은 후보 출처 및 fallback으로 유지. 접근 제한된 상세 페이지는 다시 요청하지 않는다.

### 3.2 EventsKR
실제 PC curl: 목록 200, 100580 bytes.
DOM 122558: tr.event-list-row, .event-category-cell, .event-host, .event-title-text[title], .event-prize[data-bs-original-title], .deadline-badge, a.event-list-link[href]. 상세 주소는 실제 href의 쿼리 포함 전체를 유지 (캡처에는 id가 제거됨; 별도 PC HTML 분석에서 event.php?id=... 구조 확인).
목록 행의 D-n은 후보 선별용; 상세 .event-header .event-meta의 달력 아이콘 주변 기간을 우선. .event-fact dt/dd의 주최, .desc-section의 경품/참여 방법과 본문을 추출. 목록 경품 tooltip 우선. 제목이 있는 공식 원문인지 상세 내용으로 검증. 목록 다음/번호 링크는 실제 href만 따라가고, 동일 페이지/ID 반복 시 중단. 페이지 셀렉터를 단일 .pagination 클래스에 의존하지 않는다.
DOM 122644: 지학사 샘플 .desc-section a[href]와 텍스트에서 https://www.instagram.com/p/Dgy0gBLs_g7/ 확인. 헤더 시작일과 본문 시작일이 다르지만 종료일은 12/27로 일치. event_outlink.php 경유 버튼보다 직접 원문을 우선. 캡처에서 id 누락된 event.php/event_outlink.php 단독 주소는 유효한 상세 링크로 인정하지 않는다.

### 3.3 Eventhouse
실제 PC curl: 인스타 목록 200, 518292 bytes. 전체 플랫폼 목록 /sites/index.php 후보.
DOM 122300: div.list_row.eh-news-row; .list_subject (제목에 주최사/sup 장식이 중첩되므로 제목 분리); .eh-company-mobile[title] 또는 .eh-company-desktop strong; .list_cates; .list_gift; .list_day .eh-list-dday-hover. a.eh-list-entry-link[data-eh-fgo-no]가 내부 ID(예: 323332). 상세 .list_detail.eh-point-detail, .eh-event-content, .eh-company-platform, a.eh-point-action. .page_nums 및 [aria-current=page] 사용.
DOM 122235: 로그인 화면 확인. fgo.php 경유 주소와 관련된 실제 쿼리/외부 목적지는 캡처에서 확인되지 않음. 캡처에 남은 data-eh-fgo-no로 쿼리 파라미터를 추측하지 않는다. fgo 버튼이 방문/포인트/저장 상태 변경을 유발할 수 있으므로 자동 클릭·상태 변경은 하지 않는다. 정상적으로 접근 가능한 공개 상세 HTML에서 직접 URL을 읽는다. 로그인 필요 또는 차단은 미확인으로 기록하고 제한을 우회하지 않는다. 원본 주소 없으면 실제 유효 상세/경유 주소가 확보된 경우에만 fallback으로 사용한다.

### 3.4 Tipping
실제 PC curl: 목록 200, 141827 bytes. DOM 122857/123031: #quickBannerTop .cm-bbs-list-row-new-style; .bbs-title h5, .bbs-category, .bbs-title .txt의 주최자, .keywrod 경품 키워드, .bbs-date span 기간; .bbs-date b의 진행 상태는 참고. #sdate1/#edate1 검색 입력이 존재하나 정확한 전송 방식은 원본 HTML/정상 공개 UI로 확인해야 한다. start=20 등 페이지 링크는 실 HTML에 관측됨; 20씩 증분을 무한 가정하지 않는다.
상세 모달 #quickBannerViewCon .quick-banner-view-tit, .text-view-textarea, .keyword-item. .text-view-btn은 텍스트 보기 UI. 캡처에 공개 모달 호출의 전체 URL/onclick 인수가 없어 임의 엔드포인트를 구성하지 않는다. 상세가 공개 HTML에 이미 있으면 직접 파싱, 아니면 정상 UI 탐색/공개 GET만 검증 후 사용.
한국건강가정진흥원 샘플의 .text-view-textarea에는 일반 텍스트 https://forms.gle/pa4QU1EJc1RRc55D7, 2026.12.21 낮 12시 마감, 컴포즈커피 5,000원권이 명시됨. a[href]만 검사하면 누락된다. 추첨 인원 키워드는 사용자 출력에서 제외.

## 4. Universal Link Resolver (공통 모듈)

입력: 이벤트별로 범위가 제한된 본문 HTML/텍스트, 실제 상세 페이지 URL, 이벤트 식별 정보. 전역 페이지 광고/메뉴/관련 글 영역을 후보로 삼지 않는다.
1) a[href], data-url/data-href/data-link 등 허용 속성의 명시 URL, 텍스트 노드에 적힌 http(s):// 및 명백한 www 주소, HTML 엔티티(&amp; 등), JSON/HTML에 이스케이프된 URL 문자열을 수집한다. 실제 URL 문자열만 읽고 JavaScript/eval/스크립트 실행 금지. 이미지/포스터 QR은 별도 선택 기능이며 미검출을 실패로 판단하지 않는다.
2) HTML 엔티티 및 이스케이프를 제한적으로 디코딩, 상대 href는 상세 URL 기준으로 결합. 마침표/닫는 괄호 등 본문 구두점은 URL 문법을 손상하지 않는 범위에서 제거. 인스타 /p, /reel; YouTube watch/shorts/post/youtu.be; Google Forms/네이버폼; 네이버 블로그 포스트; 공식 이벤트 상세 구분. 단축 URL은 참여 문맥이 있는 경우에만 읽기 전용으로 정상 리다이렉트 확인. 의미 있는 query (id, v, form ID 등)는 보존. 알려진 추적 매개변수만 정규화.
3) 프로필 홈, 개인정보 정책, 광고, 공유 버튼, 사이트 메인, 이미지/CDN, 로그인 링크 제외. 단순히 URL 형태만 맞는다고 해당 이벤트 링크로 판정하지 않는다. 텍스트 주변의 응모/설문/댓글/인증/제출 문맥과 동일 이벤트 근거를 함께 기록.
4) 유효성: URL 문법, 원본 링크 여부, 이벤트 일치 여부, 현재 열람 가능 여부를 별도로 판단. 확인 필요 시 제한된 GET, 짧은 timeout, 동일 소스 pace/robots/약관 준수. redirect 횟수 제한, 사설/loopback/link-local IP·파일·javascript 스킴·credentials URL 차단, 리다이렉트마다 재검사. 응모 폼에 데이터 제출하지 않는다.
5) 등급 A: 원문 열람 + 이벤트 일치; B: 해당 공고 본문에 명시된 원본이나 원문 접근 제한/미검증; C: 공식 이벤트 상세; D: 모음 사이트 유효 상세; E: 접근 실패/검증 불가. 403/429, 로그인, 200 로그인 페이지, DNS 오류를 종료로 치환하지 않는다. B는 명확한 동일 이벤트 근거가 있을 때만 F열 사용 및 미검증 메모; 불확실하면 D 유지.
6) 참여 순서 우선. 댓글/팔로우 뒤 인증 폼이면 첫 단계 게시물 F, 인증 폼/기타 후보를 F 메모에 보존. 설문 단독이면 응모 폼 우선. 링크가 검증되지 않았거나 모음 상세의 실효성이 떨어지면 기존 v3.4 F를 보존. 기존 URL은 메모/내부 source_refs에 유지해 추적 가능하게 한다.

## 5. 병합과 검증 상태

키: source:source_id는 소스 내부 유일성 검증에만 사용; 전역 키는 같은 canonical 원본 게시물/폼 + 이벤트 일치 근거 및 마감일. 같은 폼이 재사용된 경우 날짜/주최사/제목 불일치이면 합치지 않음. 원본이 없으면 주최사 정규화, 제목 핵심어(숫자/회차/시리즈 보존), 동일 마감일, 경품 또는 참여 조건 일치의 강한 근거를 모두 요구. 유사 제목 단독은 병합 금지. 주최사가 다르거나 원본 주소 충돌이면 별개 보존. 1:N 모호성은 검토 대기. 동일 주최사 여러 이벤트도 유지.
슈퍼투데이 행을 기본으로 순서/제목 보존, 보완 소스는 빈 경품/응모처와 검증된 원본 URL 보충. 신규 이벤트는 추가. 날짜별 및 전체 탭은 동일 merged record를 출력. allrows의 전역 키는 source ID 숫자만 사용하지 않도록 후속 구현. 실제 응모 결과는 수집기의 링크 등급과 별개; 자동으로 O/X 입력하지 않는다.

## 6. 실행 구조와 성능

range_runner.py에 소스별 결과 병합 경계를 추가하되 collect/BrowserFetcher 기존 동작 유지. 각 소스는 독립 실패 상태/캡, 사용자 중지/날짜 변경은 모든 작업에서 존중. 단일 실행 중에는 요청 중복 제거; 기존 20초 기본 간격과 사용자 조정 유지, 소스별 허용 범위/Retry-After가 더 느리면 그 값 우선. 403/429 발생 시 해당 소스 정지하고 우회나 자동 재요청 금지. 공개 robots.txt 및 약관 확인 전에는 신규 소스 자동 요청 기능 기본 비활성, 로컬 캡처 fixture만 검증. 허용 범위 확인 및 명시적 설정 후 활성화.
목록을 먼저 읽고 선택 날짜에 해당하는 후보만 상세 접근. 캐시: Python sqlite3, source/detail URL/hash, title/organizer/date, 링크 후보/근거/확인 시각/등급. 링크 없는 항목의 실패도 제한적 TTL로 기록, 일괄 사이트 중단 상태를 캐시해 반복 요청하지 않는다. UI는 기존 워커 큐를 사용, 스레드에서 Tk 직접 호출 금지. 로컬 캡처/저장 HTML로 파싱하는 오프라인 모드 우선. 신규 의존성 최소화(기존 BeautifulSoup/openpyxl + 표준 라이브러리); QR은 옵션으로 분리.

## 7. 수합 현황과 완료 기준

기존 날짜별 검증 페이지/마지막 페이지/미검증 페이지/실패 메모 유지. 후속 단계에는 소스별 수집건수/고유추가/원본 확보 A+B/실제 원문 검증 A/기존 링크 유지/미확인/처리 상태를 별도 표로 추가. A+B 확보율과 A 검증률을 분리 표시. 전체 완료는 모든 활성 소스의 명시적 범위 검증 성공일 때만. 하나라도 실패하면 부분 수집 및 기존 데이터 저장. 0건 실패는 진단 TXT만; 모든 활성 소스가 명시적으로 빈 목록을 확인한 경우에만 정상 빈 Excel. 수합 현황 및 F 메모에 장애와 근거를 남기고 임의로 성공 수치를 채우지 않는다.

## 8. 구현 순서/검증 게이트

- [x] 1단계: v3.4 기준 브랜치, 12열 Excel/TXT projection 및 행 높이/필터 조정, 기존 exporter regression 수정. 출력 함수의 격리 스모크 테스트 통과(12열, 기록 보존, 링크, 필터, 행 높이, 줄바꿈, TXT, 실패/빈 목록 저장). 저장소 전체 회귀 및 macOS 실행 테스트는 미실행.
- [ ] 2단계: 공통 EventRecord / LinkCandidate / resolver / merge pure functions; 로컬 fixture 기반 단위 테스트.
- [ ] 3단계: EventsKR 공개 목록·상세 adapter; 캡처 외 실제 전체 href/페이지 검증 및 이용 조건 확인.
- [ ] 4단계: Tipping 목록·모달 text-view adapter; 정상 공개 탐색과 실제 모달 URL 확인.
- [ ] 5단계: Eventhouse 목록·공개 상세 adapter; 로그인/방문 상태 변경을 피하고 실제 외부 URL 확인.
- [ ] 6단계: range_runner/GUI/installer 연동, 오류 독립성·중지·자정·캐시·설정, 수합 현황 개선.
- [ ] 7단계: Mac에서 1일 및 2일 범위 실제 허용 수집, 설치, 결과 검증. 기존 SuperToday 회귀 테스트 전체 실행.

필수 회귀: v3.4 페이지 번호/날짜 불일치, 중복 ID, 페이지 실패 후 중단, 팝업, 명시적 빈 목록, 자정, 중지 부분 저장. 추가: 지학사 href 및 body 중복 제거, 한국건강가정진흥원 bare text URL과 낮 12시, &amp; query 보존, 링크 없는 본문, 단축 URL 접근 제한, 로그인 200/403/429, 광고 제외, 같은 주최사 다른 이벤트, 숫자 ID 충돌, 원본 미확보 fallback, 부분 소스 성공, 12열 출력 및 빈 기록 열, F 링크/메모, 다른 소스 오류 시 SUTO 결과 보존.

성공 기준: 원본 URL 정밀도 우선. 같은 이벤트인지 검증된 표본에 대해 누락률/오탐률을 분리 측정하며, 실제 테스트 전에는 확보율 목표치를 실측처럼 발표하지 않는다. 실사이트 장시간 접근 허용 및 안정성은 최초 curl 200만으로 입증되지 않는다.
