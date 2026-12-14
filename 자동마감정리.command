#!/bin/zsh
cd "$(dirname "$0")" || exit 1
if [[ -n "$SUTO_PYTHON" ]]; then
  PYTHON="$SUTO_PYTHON"
elif [[ -x .venv/bin/python ]]; then
  PYTHON=.venv/bin/python
else
  PYTHON=python3
fi
if ! "$PYTHON" -c 'import bs4, openpyxl' 2>/dev/null; then
  echo 'Python 환경에 beautifulsoup4, openpyxl 설치가 필요합니다.'
  echo 'python3 -m venv .venv && .venv/bin/pip install beautifulsoup4 openpyxl'
  exit 1
fi
"$PYTHON" auto_deadline.py "$@"
code=$?
[[ -d 마감결과 ]] && open 마감결과
exit $code
