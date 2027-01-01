#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[[ $EUID != 0 ]] || { echo '请以桌面用户运行，安装时会调用 sudo'; exit 1; }
export PATH="$HOME/.cargo/bin:$PATH"
if [[ ! -x /usr/bin/python ]]; then
    if [[ " $* " == *" --dry-run "* || ${1:-} == status || ${1:-} == --help || ${1:-} == -h ]]; then
        echo '缺少 Python，请先安装 python。' >&2
        exit 1
    fi
    sudo pacman -S --needed python
fi
exec /usr/bin/python -I setup.py "$@"
