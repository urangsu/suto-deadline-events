# SUTO Auto Deadline v2

Mac에서 일반 Chrome 창으로 공개 마감 이벤트 페이지를 열고 오늘·내일·모레 목록을 수집합니다. 결과는 `마감결과/`에 XLSX와 TXT로 저장됩니다. 기존 수동 도구는 그대로 유지됩니다.

## 실행

Google Chrome과 Python 3.10 이상이 필요합니다. `자동마감정리.command`를 더블클릭하면 필요한 Python 라이브러리를 프로젝트의 `.venv`에 최초 1회 설치합니다(인터넷 필요). Chrome은 별도 창에서 열리며 기존 브라우저 프로필과 로그인 정보는 사용하지 않습니다.

- 최초 페이지: `https://www.suto.co.kr/cpevent?isActive=1&event_date=YYYY-MM-DD&calOpt=end`
- 이후 페이지: `&page=2`, `&page=3` 등.
- 기본 20초, 대기 중 터미널 `+` 또는 `=` / `-`로 5초씩 조절(5~120초). 날짜가 바뀌어도 간격 적용.
- HTTP 403/429 등 접근 거부 시 재요청하지 않고 전체 수집을 중단합니다. 실패한 0건 수집은 진단 TXT만 저장합니다. 사이트에서 자동화가 허용되는 범위 내에서 사용하세요.
- 브라우저에서도 접근 제한이 발생하면 기존 `suto.html`에서 직접 열어 복사/저장한 공개 목록을 정리할 수 있습니다.

```sh
./자동마감정리.command --interval 30
./자동마감정리.command --interval 30 --no-interactive
.venv/bin/python -m unittest -v
```

실제 사이트 및 Mac 실행은 별도 검증이 필요합니다.
