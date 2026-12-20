#!/bin/zsh
cd "$(dirname "$0")" || exit 1
if [[ -n "$SUTO_PYTHON" ]]; then
  PYTHON="$SUTO_PYTHON"
  if ! "$PYTHON" -c 'import bs4, openpyxl, playwright' 2>/dev/null; then
    echo '지정 Python에 의존성을 설치하세요: beautifulsoup4 openpyxl playwright'
    exit 1
  fi
else
  if [[ ! -x .venv/bin/python ]]; then
    python3 -m venv .venv || exit 1
  fi
  PYTHON=.venv/bin/python
  if ! "$PYTHON" -c 'import bs4, openpyxl, playwright' 2>/dev/null; then
    echo '최초 실행: 수집 도구 의존성 설치 중'
    "$PYTHON" -m pip install beautifulsoup4 openpyxl playwright || exit 1
  fi
fi
if [[ $# -eq 0 ]]; then
  "$PYTHON" suto_gui.py
else
  "$PYTHON" auto_deadline.py "$@"
fi
code=$?
[[ -d 마감결과 ]] && open 마감결과
exit $code
