#!/bin/zsh
cd "$(dirname "$0")" || exit 1
open -a "Google Chrome" "$PWD/suto.html" || open "$PWD/suto.html"
