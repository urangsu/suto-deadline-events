# SUTO Auto Deadline

Mac에서 오늘·내일·모레 마감 이벤트 목록을 수집하고 `마감결과/`에 XLSX와 TXT를 저장합니다. 기존 수동 정리 도구는 그대로 유지됩니다.

## 설치 및 실행

```sh
python3 -m venv .venv
.venv/bin/pip install beautifulsoup4 openpyxl
chmod +x 자동마감정리.command
```

`자동마감정리.command`를 더블클릭하면 첫 요청 후부터 다음 페이지 요청까지 기본 20초 대기합니다. 날짜가 바뀌어도 같은 간격을 적용합니다. 대기 중 터미널에서 `+`(또는 `=`)를 누르면 5초 증가, `-`를 누르면 5초 감소합니다. 허용 범위는 5~120초이며, 변경 즉시 현재 대기와 이후 대기에 적용됩니다. 다음 실행의 기본값은 다시 20초입니다.

```sh
./자동마감정리.command --interval 30
./자동마감정리.command --interval 30 --no-interactive
.venv/bin/python -m unittest -v
```

비대화형 환경에서는 고정 간격을 사용합니다. 접근 제한·요청 실패를 우회하지 않으며 해당 날짜 수집을 중단하고 확인 범위를 결과에 표시합니다. 실사이트 및 macOS Finder 실행은 별도 검증이 필요합니다.
